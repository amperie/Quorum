"""Recorded interaction navigation. Domain descriptions come exclusively from packs."""
from typing import Any

from quorum.core.extensions import load_plugin
from quorum.services.inspection import InspectionService, fields
from quorum.services.presentation import event_summary
from quorum.storage.queries import EvidenceQuery, ReadView


class TimelineService:
    def __init__(self, inspector: InspectionService) -> None:
        self.inspector = inspector
        self.explorer = inspector.explorer
        self.store = inspector.store

    @staticmethod
    def plugin(config):
        try:
            return load_plugin(config["scenario"])
        except (ValueError, KeyError):
            return None

    def interaction(self, run_id: str, event_id: str, view: ReadView) -> dict[str, Any]:
        selected = self.explorer.exact("events", run_id, event_id, view)["data"]
        run = self.explorer.run(run_id, view)["data"]
        config = run["config_json"]
        plugin = self.plugin(config)
        time, seq = selected["sim_time_us"], selected["commit_seq"]
        events = [e for e in self.inspector.rows("events", run_id, view, start_us=time,
                  end_us=time, through_commit_seq=seq) if e["commit_seq"] == seq]
        commits = self.store.query_evidence(EvidenceQuery(kind="commits", run_id=run_id,
            view=view, through_commit_seq=seq, descending=True, limit=1)).items
        commit = commits[0] if commits else None
        encoded = fields((commit or {}).get("record_json", {}).get("engine_commit"))
        command = fields(encoded.get("command"))
        outcome = fields(encoded.get("outcome"))
        related = [{**e, "presentation": event_summary(e, config)} for e in events]
        model_ids = set((commit or {}).get("model_call_ids", []))
        models = []
        for call_id in sorted(model_ids):
            call = self.explorer.exact("models", run_id, call_id, view)["data"]
            request = self.inspector.json_artifact(call["request_artifact_id"], view)
            record = self.inspector.json_artifact(call["response_artifact_id"], view) if call.get("response_artifact_id") else {}
            result = fields(fields(record).get("result"))
            output = fields(result.get("output"))
            try:
                projection = plugin.event_summary("core.model_output", output, config) if output and plugin else None
            except (ValueError, TypeError, KeyError, AttributeError):
                projection = None  # Optional interpretation must not hide the recorded model evidence.
            models.append({"call": call, "prompt": fields(request).get("prompt"), "output": output,
                           "response": result.get("raw_text"), "presentation": projection.model_dump() if projection else None})
        # Navigation to the last recorded decision is explicitly not a causal assertion.
        previous = self.store.query_evidence(EvidenceQuery(kind="events", run_id=run_id, view=view,
            filters={"type": "core.decided"}, end_us=time, through_commit_seq=max(0, seq - 1), descending=True, limit=1)).items
        message = fields(fields(selected.get("payload_json", {}).get("engine_event")).get("payload")).get("message_id")
        publication = None
        if message and selected["type"] in {"core.delivered", "core.delivery_skipped", "core.held"}:
            for kind in ("core.publish", "core.space_projected"):
                query = EvidenceQuery(kind="events", run_id=run_id, view=view, filters={"type": kind},
                    end_us=time, through_commit_seq=seq, descending=True, limit=min(200, self.inspector.limits["max_page_size"]))
                scanned = 0
                while scanned < 1000 and publication is None:
                    page = self.store.query_evidence(query)
                    scanned += len(page.items)
                    for event in page.items:
                        payload = fields(fields(event.get("payload_json", {}).get("engine_event")).get("payload"))
                        if payload.get("message_id", fields(payload.get("item")).get("item_id")) == message:
                            publication = {**event, "presentation": event_summary(event, config)}
                            break
                    if not page.next_cursor:
                        break
                    query.cursor = page.next_cursor
                if publication:
                    break
        return self.inspector.envelope({"event": selected, "events": related,
            "command": command, "outcome": outcome, "models": models,
            "previous_decision": previous[0] if previous else None,
            "publication": publication,
            "publication_note": "Matched by recorded message identity." if publication else "Original publication not located in the bounded lookup." if message else None,
            "grouping_note": "Events below were recorded in the same committed transition. This does not infer intent.",
            "raw_commit": commit}, view)

    def state_summary(self, run_id: str, view: ReadView) -> dict[str, Any]:
        run = self.explorer.run(run_id, view)["data"]
        plugin = self.plugin(run["config_json"])
        if plugin is None:
            return self.inspector.envelope({"facts": [], "note": "The recorded scenario pack is unavailable; use technical evidence."}, view)
        commits = self.store.query_evidence(EvidenceQuery(kind="commits", run_id=run_id, view=view, limit=1)).items
        initial = commits[0].get("record_json", {}).get("engine_initial") if commits else None
        states = self.store.query_evidence(EvidenceQuery(kind="state", run_id=run_id, view=view,
            filters={"kind": "engine_snapshot"}, descending=True, limit=1)).items
        latest = self.inspector.json_artifact(states[0]["artifact_id"], view) if states else None
        try:
            before = {f.key: f for f in plugin.state_facts(initial, run["config_json"])} if initial else {}
            after = {f.key: f for f in plugin.state_facts(latest, run["config_json"])} if latest else {}
        except (ValueError, TypeError, KeyError, AttributeError):
            return self.inspector.envelope({"facts": [], "note": "The pack could not interpret these snapshots; recorded data remain under technical evidence."}, view)
        rows = []
        for key in dict.fromkeys([*before, *after]):
            a, b = before.get(key), after.get(key)
            fact = after[key] if key in after else before[key]
            rows.append({"label": fact.label, "subject": fact.subject,
                         "before": a.value if a else None, "after": b.value if b else None,
                         "changed": a is not None and b is not None and a.value != b.value})
        return self.inspector.envelope({"facts": rows, "initial_time_us": commits[0]["sim_time_us"] if initial else None,
            "latest_time_us": states[0]["sim_time_us"] if states else None,
            "note": "Initial and latest recorded snapshots; not reconstructed intermediate state."}, view)
