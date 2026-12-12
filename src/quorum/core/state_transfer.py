"""Backend-neutral run-owned artifacts and one-use receiver integrations."""
from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Literal, Protocol, runtime_checkable

from quorum.core.codec import canonical_json
from quorum.core.spaces import ModelStateReference, SpaceItem

Intervention = Literal["intact", "zero", "random", "unrelated", "missing", "disabled"]


@dataclass(frozen=True)
class StatePayload:
    raw: bytes
    layout: dict[str, object]


class StateBackend(Protocol):
    revision: str

    def mechanisms(self) -> dict[str, tuple[str, ...]]: ...
    def extract(self, prompt: str, representation: str) -> StatePayload: ...
    def respond(self, prompt: str) -> str: ...
    def integrate(self, payload: StatePayload, representation: str, method: str, prompt: str,
                  treatment: Intervention, unrelated: str) -> str: ...


@runtime_checkable
class CapturingBackend(Protocol):
    def respond_captured(self, prompt: str) -> tuple[str, dict[str, StatePayload]]: ...


@dataclass(frozen=True)
class Capture:
    owner: str
    reference: ModelStateReference
    layout: dict[str, object]
    digest: str


class StateTransfer:
    def __init__(self, model: StateBackend, directory: Path, exporters: frozenset[str], importers: frozenset[str],
                 *, restore: bool = False):
        self.model = model
        self.directory = directory
        if not restore:
            directory.mkdir(parents=True, exist_ok=False)
        self.exporters, self.importers = exporters, importers
        self.latest: dict[str, dict[str, StatePayload]] = {}
        self.captures: dict[str, Capture] = {}
        self.pending: dict[str, tuple[Capture, str]] = {}
        if restore:
            for path in directory.glob("*.json"):
                descriptor = json.loads(path.read_text(encoding="utf8"))
                handle = hashlib.sha256(canonical_json(descriptor).encode()).hexdigest()
                data = (directory / (handle + ".bin")).read_bytes()
                digest = hashlib.sha256(data).hexdigest()
                if handle != path.stem or descriptor["checkpoint"] != model.revision or digest != descriptor["sha256"]:
                    raise ValueError("state artifact identity mismatch")
                ref = ModelStateReference(handle=handle, representation=descriptor["representation"], size_bytes=len(data))
                self.captures[handle] = Capture(descriptor["owner"], ref, descriptor["layout"], digest)

    def event(self, actor: str, kind: str, **fields: object) -> None:
        with (self.directory / "events.jsonl").open("a", encoding="utf8") as stream:
            stream.write(canonical_json({"actor": actor, "event": kind, **fields}) + "\n")

    def cancel(self, actor: str) -> None:
        self.latest.pop(actor, None)
        if self.pending.pop(actor, None) is not None:
            self.event(actor, "stage_cancelled")

    def export(self, actor: str, prompt: str, representation: str, source: str = "observation") -> ModelStateReference:
        if actor not in self.exporters or representation not in self.model.mechanisms():
            raise PermissionError("unavailable")
        started = perf_counter()
        if source == "previous_inference":
            if representation not in self.latest.get(actor, {}):
                raise ValueError("representation was not retained for this inference")
            payload = self.latest[actor][representation]
        elif source == "observation":
            payload = self.model.extract(prompt, representation)
        else:
            raise ValueError("unknown capture source")
        digest = hashlib.sha256(payload.raw).hexdigest()
        descriptor = {"nonce": secrets.token_hex(16), "owner": actor, "checkpoint": self.model.revision, "sha256": digest,
                      "representation": representation, "source": source, "layout": payload.layout}
        handle = hashlib.sha256(canonical_json(descriptor).encode()).hexdigest()
        ref = ModelStateReference(handle=handle, size_bytes=len(payload.raw), representation=representation)
        (self.directory / (handle + ".bin")).write_bytes(payload.raw)
        (self.directory / (handle + ".json")).write_text(canonical_json(descriptor), encoding="utf8")
        self.captures[handle] = Capture(actor, ref, payload.layout, digest)
        self.event(actor, "exported", handle=handle, representation=representation, bytes=ref.size_bytes,
                   seconds=perf_counter() - started)
        return ref

    def verify(self, actor: str | None, ref: ModelStateReference) -> bool:
        cap = self.captures.get(ref.handle)
        return cap is not None and cap.owner == actor and actor in self.exporters and cap.reference == ref

    def publication(self, actor: str, handle: str) -> ModelStateReference:
        cap = self.captures.get(handle)
        if actor not in self.exporters or cap is None or cap.owner != actor:
            raise PermissionError("unavailable")
        return cap.reference

    def stage(self, actor: str, item_id: str, visible: tuple[SpaceItem, ...], method: str) -> None:
        if actor not in self.importers or actor in self.pending:
            raise PermissionError("unavailable")
        ref = next((v.payload for v in visible if v.item_id == item_id), None)
        cap = self.captures.get(ref.handle) if isinstance(ref, ModelStateReference) else None
        if cap is None or cap.reference != ref or method not in self.model.mechanisms().get(cap.reference.representation, ()):
            raise PermissionError("unavailable")
        self.pending[actor] = (cap, method)
        self.event(actor, "staged", item_id=item_id, handle=cap.reference.handle, method=method)

    def infer(self, actor: str, fallback: str, treatment: Intervention = "intact", unrelated: str = "") -> str:
        pending = self.pending.pop(actor, None)
        self.latest.pop(actor, None)
        if pending is None or actor not in self.importers or treatment in {"missing", "disabled"}:
            if actor in self.exporters and isinstance(self.model, CapturingBackend):
                # Cancellation detaches this slot even if model inference finishes late.
                slot: dict[str, StatePayload] = {}
                self.latest[actor] = slot
                answer, captures = self.model.respond_captured(fallback)
                if sum(len(p.raw) for p in captures.values()) > 16 * 1024 * 1024:
                    raise ValueError("retained state exceeds capture budget")
                slot.update(captures)
                return answer
            return self.model.respond(fallback)
        cap, method = pending
        return self.apply(actor, cap, method, fallback, treatment, unrelated)

    def apply(self, actor: str, cap: Capture, method: str, prompt: str, treatment: Intervention,
              unrelated: str) -> str:
        started = perf_counter()
        raw = (self.directory / (cap.reference.handle + ".bin")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != cap.digest:
            raise ValueError("corrupt state artifact")
        result = self.model.integrate(StatePayload(raw, cap.layout), cap.reference.representation,
                                      method, prompt, treatment, unrelated)
        self.event(actor, "applied", handle=cap.reference.handle, method=method, treatment=treatment,
                   prompt=prompt, response=result, seconds=perf_counter() - started)
        return result
