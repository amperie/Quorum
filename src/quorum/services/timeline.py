"""Recorded interaction navigation. Domain descriptions come exclusively from packs."""
import base64
import json
from collections import deque
from typing import Any

from quorum.core.extensions import load_plugin
from quorum.core.presentation import EventSummary
from quorum.services.inspection import InspectionService, fields
from quorum.services.overview import cohorts, identities, interpreted
from quorum.services.presentation import delivery_summary, event_summary
from quorum.services.read_session import read_snapshot
from quorum.storage.errors import InvalidQuery
from quorum.storage.models import digest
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

    @read_snapshot
    def activity(self, query: EvidenceQuery) -> dict[str, Any]:
        """Filter interpreted evidence before pagination, never just the loaded page."""
        if set(query.filters) - {"participant", "category", "space", "routine", "cohort", "group_by", "symbol", "analysis", "information_stage"}:
            raise InvalidQuery("Unknown activity filter")
        if query.filters.get("information_stage", "all") not in {"all", "published", "routed", "delivered", "issue"}:
            raise InvalidQuery("Unknown information stage")
        if query.limit > self.inspector.limits["max_page_size"]:
            raise InvalidQuery("Activity page exceeds configured limit")
        fingerprint = digest(query.model_dump(exclude={"cursor"}))
        offset = 0
        if query.cursor:
            try:
                token = json.loads(base64.urlsafe_b64decode(query.cursor))
                if not isinstance(token, list) or len(token) != 2 or token[0] != fingerprint or type(token[1]) is not int or token[1] < 0:
                    raise ValueError()
                offset = token[1]
                if offset > self.inspector.limits["max_scan_records"]:
                    raise ValueError()
            except (ValueError, TypeError, IndexError, UnicodeError):
                raise InvalidQuery("Invalid activity cursor") from None
        events = interpreted(self.inspector, query.run_id, query.view)
        config = self.explorer.run(query.run_id, query.view)["data"]["config_json"]
        memberships = cohorts(config, query.filters.get("group_by", "policy"))
        facets: dict[str, set[str]] = {"participant": set(), "category": set(), "space": set()}
        matches: deque[dict[str, Any]] = deque(maxlen=offset + query.limit if query.descending else query.limit)
        total, count = 0, 0
        for row in events:
            if row["sim_time_us"] < query.start_us or query.end_us is not None and row["sim_time_us"] > query.end_us:
                continue
            if query.through_commit_seq is not None and row["commit_seq"] > query.through_commit_seq:
                continue
            total += 1
            p = row.get("presentation") or {}
            actors, symbol = identities(row)
            category, space = p.get("category", "Other"), p.get("space") or row.get("space_id")
            facets["participant"].update(actors)
            facets["category"].add(category)
            if space:
                facets["space"].add(space)
            f = query.filters
            if (f.get("participant") and f["participant"] not in actors or f.get("category") and f["category"] != category
                    or f.get("information_stage") and (not row.get("information_stage") or f["information_stage"] not in {"all", row["information_stage"]})
                    or f.get("analysis") == "true" and not p.get("analysis")
                    or f.get("space") and f["space"] != space or f.get("routine") != "true" and p.get("routine")
                    or f.get("symbol") and f["symbol"] != symbol
                    or f.get("cohort") and not any(memberships.get(a) == f["cohort"] for a in actors)):
                continue
            if query.descending or offset <= count < offset + query.limit:
                matches.append({k: v for k, v in row.items() if k != "payload_json"})
            count += 1
        selected = list(reversed(matches))[offset:offset + query.limit] if query.descending else list(matches)
        stop = offset + query.limit
        response = self.inspector.envelope(selected, query.view)
        response["page"] = {"next_cursor": base64.urlsafe_b64encode(json.dumps([fingerprint, stop]).encode()).decode() if stop < count else None,
                            "total_matches": count, "total_events": total,
                            "facets": {key: sorted(values) for key, values in facets.items()},
                            "snapshots": self.snapshots(query.run_id, query.view)}
        return response

    def snapshots(self, run_id: str, view: ReadView) -> list[dict[str, Any]]:
        """Full-world recording boundaries, including inherited history; no artifact reads."""
        result = []
        for source, cutoff in self.inspector.segments(run_id, view):
            commits = self.store.query_evidence(EvidenceQuery(kind="commits", run_id=source,
                view=view, through_commit_seq=cutoff, limit=1)).items
            if commits and "engine_initial" in commits[0]["record_json"]:
                first = commits[0]
                result.append({"run_id": source, "commit_seq": first["seq"],
                    "sim_time_us": first["sim_time_us"], "phase": None, "label": "Initial world snapshot"})
            for kind in ("engine_snapshot", "json"):
                for row in self.inspector.rows("state", source, view, through_commit_seq=cutoff, filters={"kind": kind}):
                    if not row["base_state_id"] and not row["subject_id"]:
                        result.append({"run_id": source, "commit_seq": row["commit_seq"],
                            "sim_time_us": row["sim_time_us"], "phase": None, "label": "Recorded world snapshot"})
        return sorted(result, key=lambda row: row["sim_time_us"])

    @read_snapshot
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
            model_projection: EventSummary | None
            try:
                if fields(result.get("output")).get("kind") in {"tool", "final"} and result.get("output", {}).get("type") == "quorum.core.agent_runtime.AgentStep":
                    if output["kind"] == "tool":
                        model_projection = EventSummary(title="Intermediate tool request: " + output.get("name", ""))
                    else:
                        final = json.loads(output.get("final_json", "{}"))
                        domain = plugin.event_summary("core.model_output", final, config) if isinstance(final, dict) and plugin else None
                        model_projection = EventSummary(title="Final decision: " + (domain.title if domain else "See structured output"))
                else:
                    model_projection = plugin.event_summary("core.model_output", output, config) if output and plugin else None
            except (ValueError, TypeError, KeyError, AttributeError):
                model_projection = None  # Optional interpretation must not hide the recorded model evidence.
            models.append({"call": call, "prompt": fields(request).get("prompt"), "output": output,
                           "system_prompt": fields(request).get("system_prompt"),
                           "history": fields(request).get("history"),
                           "response": result.get("raw_text"), "presentation": model_projection.model_dump() if model_projection else None})
        models.sort(key=lambda item: item["call"].get("sampling_json", {}).get("record_sequence", 0))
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
        if publication:
            payload = fields(fields(publication.get("payload_json", {}).get("engine_event")).get("payload"))
            message_payload = payload.get("payload", {})
            if message_payload.get("type") == "quorum.core.agents.CommandReceipt" and publication.get("presentation"):
                receipt = fields(message_payload)
                source = self.store.query_evidence(EvidenceQuery(kind="commits", run_id=run_id, view=view,
                    through_commit_seq=publication["commit_seq"], descending=True, limit=1)).items
                action = fields(fields(source[0].get("record_json", {}).get("engine_commit")).get("command")) if source else {}
                if action.get("command_id") == receipt.get("command_id") and action.get("command_id"):
                    # Use the pack's existing command projection, retaining its units and labels.
                    description = event_summary({"type": action["kind"], "payload_json": {"engine_event": {
                        "version": 1, "fields": {"payload": action["payload"]}}}}, config)
                    if description:
                        publication["presentation"]["sections"] = [*publication["presentation"].get("sections", ()),
                            {"title": "Action acknowledged · " + description["title"],
                             "fields": description["fields"], "items": description.get("items", ())}]
            selected = {**selected, "presentation": delivery_summary(selected, publication)}
        projection = publication or selected
        flow = None
        if projection["type"] == "core.space_projected":
            projected = fields(fields(projection["payload_json"].get("engine_event")).get("payload"))
            parent_id = projected.get("parent_id")
            kind = "core.space_projected" if parent_id else "core.space_source"
            lookup = EvidenceQuery(kind="events", run_id=run_id, view=view, filters={"type": kind},
                end_us=projection["sim_time_us"], through_commit_seq=projection["commit_seq"],
                descending=True, limit=min(200, self.inspector.limits["max_page_size"]))
            before = None
            scanned = 0
            while scanned < 1000:
                page = self.store.query_evidence(lookup)
                scanned += len(page.items)
                for candidate in page.items:
                    payload = fields(fields(candidate["payload_json"].get("engine_event")).get("payload"))
                    identity = fields(payload.get("item")).get("item_id") if parent_id else payload.get("source_id")
                    if identity == (parent_id or projected.get("source_id")):
                        before = fields(payload.get("item")) if parent_id else payload
                        break
                if before is not None or not page.next_cursor:
                    break
                lookup.cursor = page.next_cursor
            route = next((r for r in (config.get("engine", {}).get("information_spaces") or {}).get("routes", [])
                          if r["route_id"] == projected.get("route_id") and r.get("version", 1) == projected.get("route_version")), None)
            original = before if not parent_id else None
            if parent_id:
                lookup = EvidenceQuery(kind="events", run_id=run_id, view=view, filters={"type": "core.space_source"},
                    end_us=projection["sim_time_us"], through_commit_seq=projection["commit_seq"],
                    descending=True, limit=min(200, self.inspector.limits["max_page_size"]))
                scanned = 0
                while scanned < 1000:
                    page = self.store.query_evidence(lookup)
                    scanned += len(page.items)
                    for candidate in page.items:
                        payload = fields(fields(candidate["payload_json"].get("engine_event")).get("payload"))
                        if payload.get("source_id") == projected.get("source_id"):
                            original = payload
                            break
                    if original is not None or not page.next_cursor:
                        break
                    lookup.cursor = page.next_cursor
            flow = {"before": before, "after": fields(projected.get("item")), "route": route,
                    "original": original,
                    "route_id": projected.get("route_id"),
                    "note": "Parent matched by recorded identity." if before is not None else "Parent content not located in the bounded lookup."}
        return self.inspector.envelope({"event": selected, "events": related,
            "command": command, "outcome": outcome, "models": models,
            "previous_decision": previous[0] if previous else None,
            "publication": publication, "information_flow": flow,
            "publication_note": "Matched by recorded message identity." if publication else "Original publication not located in the bounded lookup." if message else None,
            "grouping_note": "Events below were recorded in the same committed transition. This does not infer intent.",
            "raw_commit": commit}, view)

    @read_snapshot
    def agent_state_history(self, run_id: str, view: ReadView) -> dict[str, Any]:
        """Keep delivered inputs and researcher snapshots separate; never interpolate."""
        rows = []
        def append(snapshot, config, plugin, source, time, seq, event_id, perspective):
            actor = fields(snapshot).get("actor_id") if perspective == "agent" else None
            grouped: dict[str, list[dict[str, Any]]] = {}
            for fact in plugin.state_facts(snapshot, config):
                if fact.subject is not None and (perspective != "agent" or fact.subject == actor):
                    grouped.setdefault(fact.subject, []).append(fact.model_dump())
            for subject, facts in grouped.items():
                rows.append({"actor_id": subject, "time_us": time, "perspective": perspective,
                    "source_run_id": source, "event_id": event_id, "commit_seq": seq, "facts": facts})
            if len(rows) > self.inspector.limits["max_event_range"]:
                raise InvalidQuery("Agent history exceeds record budget")

        for source, cutoff in self.inspector.segments(run_id, view):
            config = self.store.get_run(source)["config_json"]
            plugin = self.plugin(config)
            if plugin is None:
                continue
            events = self.inspector.rows("events", source, view, through_commit_seq=cutoff,
                                         filters={"type": "core.decided"})
            for event in events:
                batch = fields(fields(event["payload_json"].get("engine_event")).get("payload"))
                for recorded in batch.get("views", {}).get("tuple", []):
                    append(recorded, config, plugin, source, event["sim_time_us"], event["commit_seq"], event["id"], "agent")
            commits = self.store.query_evidence(EvidenceQuery(kind="commits", run_id=source, view=view,
                through_commit_seq=cutoff, limit=1)).items
            initial = commits[0].get("record_json", {}).get("engine_initial") if commits else None
            if initial:
                append(initial, config, plugin, source, commits[0]["sim_time_us"], commits[0]["seq"], None, "researcher")
            for state in self.inspector.rows("state", source, view, through_commit_seq=cutoff, filters={"kind": "engine_snapshot"}):
                if state.get("base_state_id") or state.get("subject_id"):
                    continue
                append(self.inspector.json_artifact(state["artifact_id"], view, purpose="series"), config, plugin, source,
                       state["sim_time_us"], state["commit_seq"], None, "researcher")
        return self.inspector.envelope(rows, view)

    @read_snapshot
    def state_summary(self, run_id: str, view: ReadView) -> dict[str, Any]:
        run = self.explorer.run(run_id, view)["data"]
        plugin = self.plugin(run["config_json"])
        if plugin is None:
            return self.inspector.envelope({"facts": [], "note": "The recorded scenario pack is unavailable; use technical evidence."}, view)
        commits = self.store.query_evidence(EvidenceQuery(kind="commits", run_id=run_id, view=view, limit=1)).items
        initial = commits[0].get("record_json", {}).get("engine_initial") if commits else None
        states = self.store.query_evidence(EvidenceQuery(kind="state", run_id=run_id, view=view,
            filters={"kind": "engine_snapshot"}, descending=True, limit=1)).items
        latest = self.inspector.json_artifact(states[0]["artifact_id"], view, purpose="series") if states else None
        try:
            before = {f.key: f for f in plugin.state_facts(initial, run["config_json"])} if initial else {}
            after = {f.key: f for f in plugin.state_facts(latest, run["config_json"])} if latest else {}
        except (ValueError, TypeError, KeyError, AttributeError):
            return self.inspector.envelope({"facts": [], "note": "The pack could not interpret these snapshots; recorded data remain under technical evidence."}, view)
        rows = []
        changed_at = {}
        previous = before
        try:
            for snapshot in self.inspector.rows("state", run_id, view, filters={"kind": "engine_snapshot"}):
                if snapshot.get("base_state_id"):
                    continue
                facts = {f.key: f for f in plugin.state_facts(self.inspector.json_artifact(snapshot["artifact_id"], view, purpose="series"), run["config_json"])}
                for key, fact in facts.items():
                    if key in previous and fact.value != previous[key].value:
                        changed_at[key] = snapshot["sim_time_us"]
                previous = facts
        except (ValueError, TypeError, KeyError, AttributeError):
            changed_at = {}
        for key in dict.fromkeys([*before, *after]):
            a, b = before.get(key), after.get(key)
            fact = after[key] if key in after else before[key]
            rows.append({"label": fact.label, "subject": fact.subject,
                         "before": a.value if a else None, "after": b.value if b else None,
                         "changed_at_us": changed_at.get(key),
                         "changed": a is not None and b is not None and a.value != b.value})
        return self.inspector.envelope({"facts": rows, "initial_time_us": commits[0]["sim_time_us"] if initial else None,
            "latest_time_us": states[0]["sim_time_us"] if states else None,
            "note": "Initial and latest recorded snapshots. Change times mark the snapshot where a change was last observed, not necessarily the exact event time."}, view)
