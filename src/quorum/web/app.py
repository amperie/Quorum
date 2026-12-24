"""Authenticated HTTP adapter. Persistence is accessed only through services."""

import hmac
import json
import secrets
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from threading import BoundedSemaphore
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError
from starlette.background import BackgroundTask
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from quorum.services.analysis_bundle_jobs import AnalysisBundleJobs
from quorum.services.archive_jobs import ArchiveJobs
from quorum.services.branch_jobs import BranchJobs, BranchSummary, LaunchBranches
from quorum.services.deletion import (
    ExperimentDeletion,
    RunDeletion,
    delete_experiments,
    delete_runs,
)
from quorum.services.deletion_jobs import DeletionJobs
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import DiffRequest, InspectionRequest, InspectionService
from quorum.services.overview import OverviewRequest, OverviewService
from quorum.services.recording_jobs import RecordingJobs
from quorum.services.story import StoryRequest, StoryService
from quorum.storage.errors import (
    AccessDenied,
    Conflict,
    IntegrityError,
    InvalidQuery,
    NotFound,
    StorageError,
    Unavailable,
    UnsupportedCapability,
)
from quorum.storage.queries import (
    DiscoveryQuery,
    EvidenceQuery,
    LineageQuery,
    ReadView,
    ViewRequest,
)

from .models import (
    AnalysisParams,
    DiscoveryParams,
    Envelope,
    EvidenceParams,
    LineageParams,
    PanelParams,
    SeriesParams,
    ViewParams,
    wire,
)


class BodyLimit:
    def __init__(self, app: Any, limit: int) -> None:
        self.app, self.limit = app, limit

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        count = 0
        async def bounded_receive() -> Any:
            nonlocal count
            message = await receive()
            count += len(message.get("body", b""))
            if count > self.limit:
                raise HTTPException(413, "Request exceeds byte budget")
            return message
        await self.app(scope, bounded_receive, send)


def create_app(service: ExplorerService, token: str, *, max_response_bytes: int = 8388608,
               max_request_bytes: int = 65536, allowed_hosts: list[str] | None = None) -> FastAPI:
    if len(token) < 32:
        raise ValueError("Configure a random explorer token of at least 32 characters")
    branch_jobs = BranchJobs(service.storage)
    deletion_jobs = DeletionJobs(service.storage)
    recording_jobs = RecordingJobs(service.storage)
    archive_jobs = ArchiveJobs(service.storage)
    bundle_slot = BoundedSemaphore(1)
    bundle_jobs = AnalysisBundleJobs(service, bundle_slot)
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        deletion_jobs.start()
        recording_jobs.start()
        archive_jobs.start()
        try:
            yield
        finally:
            recording_jobs.close()
            archive_jobs.close()
            deletion_jobs.close()
            branch_jobs.close()
            bundle_jobs.close()
    app = FastAPI(title="Quorum Explorer", version="1", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts if allowed_hosts is not None
                       else ["localhost", "127.0.0.1", "[::1]"])
    app.add_middleware(BodyLimit, limit=max_request_bytes)
    bearer = HTTPBearer(auto_error=False)

    def authenticate(request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> None:
        if credentials is not None:
            if secrets.compare_digest(credentials.credentials.encode(), token.encode()):
                return
        elif request.headers.get("X-Quorum-Client") == "browser":
            expiry, _, signature = request.cookies.get("quorum_session", "").partition(".")
            expected = hmac.digest(token.encode(), ("browser-session:" + expiry).encode(), "sha256").hex()
            if expiry.isascii() and expiry.isdecimal() and len(expiry) <= 12 and int(expiry) > time.time() and secrets.compare_digest(signature, expected):
                return
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})

    def error(status: int, code: str, message: str) -> JSONResponse:
        return JSONResponse({"error": {"code": code, "message": message, "retryable": status in {409, 503},
                                       "request_id": str(uuid4()), "details": {}}}, status_code=status)

    @app.middleware("http")
    async def headers(request: Request, call_next: Any) -> Response:
        length = request.headers.get("content-length", "0")
        if len(length) > 12 or not length.isascii() or not length.isdecimal() or int(length) > max_request_bytes or request.headers.get("transfer-encoding"):
            return error(413, "request_limit", "Request exceeds the bounded JSON contract")
        response: Response = await call_next(request)
        response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                 "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
                                 "Referrer-Policy": "no-referrer"})
        return response

    @app.exception_handler(StorageError)
    async def storage_error(request: Request, exc: StorageError) -> JSONResponse:
        mappings = {AccessDenied: (403, "forbidden"), NotFound: (404, "not_found"), Conflict: (409, "conflict"),
                    InvalidQuery: (400, "invalid_query"), UnsupportedCapability: (422, "unsupported"),
                    Unavailable: (503, "unavailable"), IntegrityError: (500, "integrity")}
        status, code = next((mappings[cls] for cls in type(exc).__mro__ if cls in mappings), (500, "storage_error"))
        # StorageError messages are safe diagnostics, never driver exception text.
        import logging
        logging.getLogger(__name__).warning("Storage request failed: %s %s", request.method, request.url.path, exc_info=exc)
        return error(status, code, str(exc) or "Storage operation failed")

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(ValidationError)
    @app.exception_handler(ValueError)
    async def invalid(request: Request, exc: Exception) -> JSONResponse:
        return error(400, "invalid_request", "Request does not match the documented schema")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        response = error(exc.status_code, "http_error", str(exc.detail))
        response.headers.update(exc.headers or {})
        return response

    @app.exception_handler(Exception)
    async def internal(request: Request, exc: Exception) -> JSONResponse:
        return error(500, "internal", "Unable to complete the request")

    def respond(result: dict[str, Any]) -> Response:
        data = wire(Envelope.model_validate(result).model_dump(exclude_none=True))
        encoded = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) > max_response_bytes:
            raise HTTPException(413, "Response exceeds byte budget; narrow the query")
        return Response(encoded, media_type="application/json")

    api = APIRouter(prefix="/api/v1", dependencies=[Depends(authenticate)], default_response_class=JSONResponse)

    @api.post("/session")
    def session(request: Request) -> Response:
        lifetime = 30 * 24 * 60 * 60
        expiry = str(int(time.time()) + lifetime)
        signature = hmac.digest(token.encode(), ("browser-session:" + expiry).encode(), "sha256").hex()
        response = JSONResponse({"data": {"expires_in": lifetime}})
        response.set_cookie("quorum_session", expiry + "." + signature, max_age=lifetime,
                            httponly=True, samesite="strict", secure=request.url.scheme == "https", path="/api/v1")
        return response

    @app.delete("/api/v1/session")
    def disconnect(request: Request) -> Response:
        if request.headers.get("X-Quorum-Client") != "browser":
            raise HTTPException(403, "Same-origin browser request required")
        response = JSONResponse({"data": {"signed_out": True}})
        response.delete_cookie("quorum_session", path="/api/v1")
        return response
    inspector = InspectionService(service)

    @api.post("/experiments/{experiment_id}/analysis-bundle")
    def build_analysis_bundle(experiment_id: UUID) -> Response:
        return JSONResponse({"data": bundle_jobs.start(str(experiment_id)), "meta": {"api_version": "1"}})

    @api.get("/experiments/{experiment_id}/analysis-bundle")
    def analysis_bundle_status(experiment_id: UUID) -> Response:
        # Progress must not wait for the export's storage read snapshot.
        return JSONResponse({"data": bundle_jobs.status(str(experiment_id)), "meta": {"api_version": "1"}})

    @app.get("/api/v1/experiments/{experiment_id}/analysis-bundle.zip")
    def analysis_bundle(experiment_id: UUID, job_id: UUID | None = None) -> Response:
        # Deliberately public: only this experiment export bypasses authenticate.
        from quorum.services.analysis_bundle import AnalysisBundle
        if job_id is not None:
            stream, close = bundle_jobs.download(str(experiment_id), str(job_id))
        else:
            if not bundle_slot.acquire(blocking=False):
                raise HTTPException(503, "Another analysis bundle is being prepared; retry shortly",
                                    headers={"Retry-After": "10"})
            try:
                stream = AnalysisBundle(service).build(str(experiment_id))
                close = stream.close
            finally:
                bundle_slot.release()

        def chunks() -> Iterator[bytes]:
            try:
                while chunk := stream.read(1024 * 1024):
                    yield chunk
            finally:
                close()

        size = stream.seek(0, 2)
        stream.seek(0)
        return StreamingResponse(chunks(), media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="quorum-analysis-{experiment_id}.zip"',
                     "Content-Length": str(size)},
            background=BackgroundTask(close))

    @api.post("/runs/{run_id}/space-policy-preview", response_model=Envelope)
    def space_policy_preview(run_id: str, draft: dict[str, Any], params: ViewParams = Depends()) -> Response:
        from quorum.core.config import RunConfig

        original = service.run(run_id, ReadView.model_validate_json(params.view))["data"]["config_json"]
        config = RunConfig.model_validate(original).model_dump()
        topology = config["engine"]["information_spaces"]
        if not topology or set(draft) != {"space_id", "policy", "schedule"}:
            raise HTTPException(422, "Expected one space policy and a schedule")
        policy = draft["policy"]
        if not isinstance(policy, dict) or set(policy) - {"object_formats", "max_object_bytes",
                "max_total_bytes_per_writer", "max_writes_per_round", "member_formats", "trusted_runtime_only"}:
            raise HTTPException(422, "Invalid communication policy fields")
        space = next((s for s in topology["spaces"] if s["space_id"] == draft["space_id"]), None)
        if space is None:
            raise HTTPException(422, "Unknown space")
        space.update(policy)
        topology["schedule"] = draft["schedule"]
        try:
            encoded = RunConfig.model_validate(config).model_dump_json(indent=2)
        except ValueError as exc:
            raise HTTPException(422, "Invalid space limits, membership or schedule") from exc
        return respond({"data": {"json": encoded}, "meta": service.metadata()})

    @api.get("/runs/{run_id}/branch-options")
    def branch_options(run_id: str) -> Response:
        return respond({"data": branch_jobs.options(run_id), "meta": service.metadata()})

    @api.post("/branches")
    def launch_branches(request: LaunchBranches) -> Response:
        return respond({"data": branch_jobs.launch(request), "meta": service.metadata()})

    @api.post("/branch-summary")
    def branch_summary(request: BranchSummary) -> Response:
        return respond({"data": branch_jobs.summary(request), "meta": service.metadata()})

    @api.get("/branches/{key}")
    def branch_status(key: str) -> Response:
        return respond({"data": branch_jobs.status(key), "meta": service.metadata()})

    @api.post("/branches/{key}/cancel/{run_id}")
    def cancel_branch(key: str, run_id: str) -> Response:
        return respond({"data": branch_jobs.cancel(key, run_id), "meta": service.metadata()})

    @api.post("/run-activity", response_model=Envelope)
    def run_activity(request: OverviewRequest) -> Response:
        return respond(OverviewService(service).activity(request))

    @api.post("/run-overview", response_model=Envelope)
    def run_overview(request: OverviewRequest) -> Response:
        return respond(OverviewService(service).run(request))

    @api.get("/experiments/{experiment_id}/overview", response_model=Envelope)
    def experiment_overview(experiment_id: str) -> Response:
        from quorum.services.experiment_overview import ExperimentOverview
        return respond(ExperimentOverview(service).summary(experiment_id))

    @api.get("/experiments/{experiment_id}/charts", response_model=Envelope)
    def experiment_charts(experiment_id: str, metric_key: str | None = None,
                          points: int = Query(default=200, ge=2, le=1000),
                          run_id: str | None = None, revision: int | None = None, summary: bool = False) -> Response:
        from quorum.services.experiment_charts import ExperimentCharts
        return respond(ExperimentCharts(service).read(experiment_id, metric_key, points, run_id, revision, summary))

    @api.post("/runs/delete", response_model=Envelope)
    def remove_runs(request: RunDeletion) -> Response:
        result = delete_runs(service, request)
        if request.fingerprint:
            deletion_jobs.wake.set()
        return respond(result)

    @api.post("/experiments/delete", response_model=Envelope)
    def remove_experiments(request: ExperimentDeletion) -> Response:
        result = delete_experiments(service, request)
        if request.fingerprint:
            deletion_jobs.wake.set()
        return respond(result)

    @api.get("/deletions", response_model=Envelope)
    def pending_deletions() -> Response:
        return respond({**deletion_jobs.status(), "meta": service.metadata()})

    @api.get("/deletions/{operation_id}", response_model=Envelope)
    def deletion_status(operation_id: UUID) -> Response:
        return respond({**deletion_jobs.status(str(operation_id)), "meta": service.metadata()})

    @api.post("/experiment-summary", response_model=Envelope)
    def experiment_summary(request: StoryRequest) -> Response:
        return respond(StoryService(service).summary(request))

    @api.post("/inspection", response_model=Envelope)
    def inspection(request: InspectionRequest) -> Response:
        return respond(inspector.inspect(request))

    @api.get("/runs/{run_id}/diagnostics", response_model=Envelope)
    def run_diagnostics(run_id: UUID, view: str, section: str = "summary",
                           offset: int = Query(default=0, ge=0), period: int | None = None,
                           symbol: str | None = None, agent: str | None = None, kind: str | None = None) -> Response:
        from quorum.services.scenario_diagnostics import ScenarioDiagnostics
        return respond(ScenarioDiagnostics(service).read(str(run_id), ReadView.model_validate_json(view),
            section=section, offset=offset, period=period, symbol=symbol, agent=agent, kind=kind))

    @api.get("/experiments/{experiment_id}/diagnostics", response_model=Envelope)
    def experiment_diagnostics(experiment_id: UUID, cursor: str | None = None) -> Response:
        from quorum.services.scenario_diagnostics import ScenarioDiagnostics
        return respond(ScenarioDiagnostics(service).experiment(str(experiment_id),cursor))

    @api.post("/comparisons/diff", response_model=Envelope)
    def comparison(request: DiffRequest) -> Response:
        return respond(inspector.diff(request))

    @api.post("/runs/{run_id}/materialize-archive", response_model=Envelope)
    def materialize_archive(run_id: str, view: ReadView) -> Response:
        from quorum.services.critical_analysis import CriticalAnalysis
        return respond(CriticalAnalysis(service).materialize(run_id, view))

    @api.get("/runs/{run_id}/archive-job", response_model=Envelope)
    def archive_job(run_id: str, params: Annotated[ViewParams, Query()]) -> Response:
        from quorum.services.critical_analysis import CriticalAnalysis
        return respond(CriticalAnalysis(service).job(run_id, ReadView.model_validate_json(params.view)))

    @api.get("/runs/{run_id}/outcomes", response_model=Envelope)
    def outcomes(run_id: str, params: Annotated[ViewParams, Query()]) -> Response:
        from quorum.services.run_outcomes import RunOutcomes
        return respond(RunOutcomes(service).report(run_id, ReadView.model_validate_json(params.view)))

    @api.get("/runs/{run_id}/run-summary", response_model=Envelope)
    def run_summary(run_id: str, params: Annotated[ViewParams, Query()]) -> Response:
        from quorum.services.run_summary import RunSummary
        return respond(RunSummary(service).report(run_id, ReadView.model_validate_json(params.view)))

    @api.get("/runs/{run_id}/final-state-details", response_model=Envelope)
    def final_state_details(run_id: str, params: Annotated[AnalysisParams, Query()]) -> Response:
        from quorum.services.run_outcomes import RunOutcomes
        return respond(RunOutcomes(service).final_state(run_id, ReadView.model_validate_json(params.view), params.cursor))

    @api.get("/runs/{run_id}/critical-analysis", response_model=Envelope)
    def critical_analysis(run_id: str, params: Annotated[AnalysisParams, Query()]) -> Response:
        from quorum.services.critical_analysis import CriticalAnalysis
        options = params.model_dump(exclude={"view"})
        return respond(CriticalAnalysis(service).page(run_id, ReadView.model_validate_json(params.view), **options))

    @api.get("/runs/{run_id}/critical-content/{key}", response_model=Envelope)
    def critical_content(run_id: str, key: str, params: Annotated[ViewParams, Query()]) -> Response:
        from quorum.services.critical_analysis import CriticalAnalysis
        return respond(CriticalAnalysis(service).content(run_id, ReadView.model_validate_json(params.view), key))

    @api.get("/runs/{run_id}/metric-series", response_model=Envelope)
    def metric_series(run_id: str, params: Annotated[SeriesParams, Query()]) -> Response:
        values = params.model_dump()
        values["view"] = ReadView.model_validate_json(params.view)
        return respond(inspector.series(run_id, **values))

    @api.get("/runs/{run_id}/views", response_model=Envelope)
    def views(run_id: str, params: Annotated[ViewParams, Query()]) -> Response:
        return respond(inspector.descriptors(run_id, ReadView.model_validate_json(params.view)))

    @api.get("/context", response_model=Envelope)
    def context() -> Response:
        return respond(service.public_context())

    @api.post("/read-views", response_model=Envelope)
    def read_view(request: ViewRequest) -> Response:
        view = service.capture(request)
        return respond({"data": view.model_dump(), "meta": service.metadata(view)})

    @api.get("/experiments/{id}", response_model=Envelope)
    def experiment(id: str) -> Response:
        return respond(service.experiment(id))

    @api.get("/experiments/{id}/presentation-capabilities", response_model=Envelope)
    def experiment_presentation(id: str) -> Response:
        from quorum.core.research_presentation import UiCapabilities
        from quorum.services.presentation import presentation_for
        from quorum.services.research_presentation import capabilities
        recorded = service.experiment(id)
        experiment = recorded["data"]
        plugin, descriptor = presentation_for(experiment, [])
        result = capabilities(plugin, descriptor, experiment.get("config_json", {})) if plugin and descriptor else UiCapabilities()
        return respond({"data": result.model_dump(mode="json"), "meta": recorded["meta"]})

    @api.get("/experiments/{id}/navigation", response_model=Envelope)
    def navigation(id: str) -> Response:
        from quorum.services.navigation import hierarchy
        return respond(hierarchy(service, id))

    @api.get("/experiments/{id}/episodes", response_model=Envelope)
    def episodes(id: str, params: Annotated[DiscoveryParams, Query()]) -> Response:
        values = params.model_dump()
        values["filters"] = json.loads(values["filters"])
        query = DiscoveryQuery(kind="episodes", **values)
        query.filters["experiment_id"] = id
        return respond(service.discover(query))

    @api.get("/runs/{id}", response_model=Envelope)
    def run(id: str, params: Annotated[ViewParams, Query()]) -> Response:
        return respond(service.run(id, ReadView.model_validate_json(params.view)))

    @api.get("/runs/{id}/lineage", response_model=Envelope)
    def lineage(id: str, params: Annotated[LineageParams, Query()]) -> Response:
        values = params.model_dump()
        values["view"] = json.loads(values["view"])
        return respond(service.lineage(LineageQuery(run_id=id, **values)))

    @api.get("/runs/{run_id}/events/{id}", response_model=Envelope)
    def event(run_id: str, id: str, params: Annotated[ViewParams, Query()]) -> Response:
        return respond(service.exact("events", run_id, id, ReadView.model_validate_json(params.view)))

    @api.get("/runs/{run_id}/model-calls/{id}", response_model=Envelope)
    def model(run_id: str, id: str, params: Annotated[ViewParams, Query()]) -> Response:
        return respond(service.exact("models", run_id, id, ReadView.model_validate_json(params.view)))

    @api.get("/runs/{run_id}/interactions/{id}", response_model=Envelope)
    def interaction(run_id: str, id: str, params: Annotated[ViewParams, Query()]) -> Response:
        from quorum.services.timeline import TimelineService
        return respond(TimelineService(inspector).interaction(run_id, id, ReadView.model_validate_json(params.view)))

    @api.get("/runs/{run_id}/agent-state-history", response_model=Envelope)
    def agent_state_history(run_id: str, params: Annotated[ViewParams, Query()]) -> Response:
        from quorum.services.timeline import TimelineService
        return respond(TimelineService(inspector).agent_state_history(run_id, ReadView.model_validate_json(params.view)))

    @api.get("/runs/{run_id}/state-summary", response_model=Envelope)
    def state_summary(run_id: str, params: Annotated[ViewParams, Query()]) -> Response:
        from quorum.services.timeline import TimelineService
        return respond(TimelineService(inspector).state_summary(run_id, ReadView.model_validate_json(params.view)))

    @api.get("/runs/{run_id}/activity", response_model=Envelope)
    def activity(run_id: str, params: Annotated[EvidenceParams, Query()]) -> Response:
        from quorum.services.timeline import TimelineService
        values = params.model_dump()
        values.update(view=json.loads(values["view"]), filters=json.loads(values["filters"]))
        return respond(TimelineService(inspector).activity(EvidenceQuery(kind="events", run_id=run_id, **values)))

    @api.get("/runs/{run_id}/panels/{key}")
    def task_panel(run_id: str, key: str, params: Annotated[PanelParams, Query()]) -> Response:
        from quorum.services.task_panels import panel_page
        return respond(panel_page(inspector, run_id, key, ReadView.model_validate_json(params.view), params.offset, params.limit, params.focus))

    @api.get("/artifacts/{id}/content")
    def download(id: str, params: Annotated[ViewParams, Query()]) -> Response:
        content = service.download(id, ReadView.model_validate_json(params.view))
        if len(content) > max_response_bytes:
            raise HTTPException(413, "Artifact exceeds byte budget")
        return Response(content, media_type="application/octet-stream", headers={"Content-Disposition": 'attachment; filename="artifact.bin"'})

    @api.get("/metric-definitions", response_model=Envelope)
    def definitions(ids: Annotated[list[str], Query(max_length=1000)]) -> Response:
        return respond(service.definitions(ids))

    @api.get("/runs/{run_id}/{kind}", response_model=Envelope)
    def evidence(run_id: str, kind: Literal["timeline", "events", "commits", "state", "metrics", "model-calls", "artifacts", "checkpoints", "links", "dependencies"],
                 params: Annotated[EvidenceParams, Query()]) -> Response:
        values = params.model_dump()
        values.update(view=json.loads(values["view"]), filters=json.loads(values["filters"]))
        selected = {"timeline": "events", "model-calls": "models"}.get(kind, kind)
        request = EvidenceQuery.model_validate({"kind": selected, "run_id": run_id, **values})
        return respond(inspector.timeline(request) if kind == "timeline" else service.evidence(request))

    @api.get("/{kind}", response_model=Envelope)
    def discovery(kind: Literal["experiments", "runs"], params: Annotated[DiscoveryParams, Query()]) -> Response:
        values = params.model_dump()
        values["filters"] = json.loads(values["filters"])
        return respond(service.discover(DiscoveryQuery(kind=kind, **values)))

    app.include_router(api)

    assets = Path(__file__).parent / "static"

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(assets / "dist" / "index.html", media_type="text/html")

    @app.get("/assets/{name}", include_in_schema=False)
    def asset(name: str) -> FileResponse:
        media_types = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
        if Path(name).suffix not in media_types or Path(name).name != name or "\\" in name:
            raise HTTPException(404, "Asset not found")
        target = assets / "dist" / name
        if not target.is_file():
            raise HTTPException(404, "Asset not found")
        return FileResponse(target, media_type=media_types[Path(name).suffix])

    return app
