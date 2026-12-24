"""Build generic analysis rows; installed packs own metric meaning and values."""
import json

from quorum.core.agent_runtime import AgentTurnRecord
from quorum.core.analysis import AnalysisContent, AnalysisDocument, AnalysisRecord, MetricSample
from quorum.core.extensions import load_plugin
from quorum.core.metrics import RoundMetric, RoundMetrics
from quorum.core.presentation import MetricDescription
from quorum.core.tools import ToolCallRecord
from quorum.storage.models import digest


def declared_series_metadata(recorded: dict, declared: MetricDescription) -> dict:
    """Only match the same recorded key, version, units and participant."""
    if any(recorded.get(key) != getattr(declared, key) for key in ("key", "metric_version", "units", "participant")):
        return recorded
    return {**declared.model_dump(), **recorded}


class AnalysisBuilder:
    def __init__(self, run):
        self.run = run
        self.plugin = load_plugin(run["config_json"]["scenario"])
        self.metrics = []
        self.definitions = {}
        self.records, self.models, self.contents, self.publications = [], [], {}, {}
        self.event_sequence = 0
        self.messages = {}
        self.spaces = {s["space_id"]: s for s in (run["config_json"].get("engine", {}).get("information_spaces") or {}).get("spaces", [])}

    def content(self, value, access_class="researcher-only", subject_id=None):
        key = digest([access_class, subject_id, value])
        self.contents.setdefault(key, AnalysisContent(key=key, value=value, access_class=access_class, subject_id=subject_id))
        return key

    def model(self, call, record, sequence, time_us):
        row = call.model_dump(mode="json")
        row["content_key"] = self.content(record)
        self.models.append((row, sequence, time_us))

    def append(self, events, sequence, codec):
        from quorum.services.overview import compact_event

        for event in events:
            self.event_sequence += 1
            raw = {**{name: getattr(event, name) for name in type(event).model_fields}, "run_id": self.run["id"], "source_run_id": self.run["id"],
                "inherited": False, "commit_seq": sequence, "seq": self.event_sequence}
            compact = compact_event(raw, self.run["config_json"], self.plugin, self.publications)
            decoded = codec.decode(event.payload_json["engine_event"]) if event.type.startswith("core.") and event.type != "core.decided" else None
            actor_id = decoded.payload.actor_id if decoded and isinstance(decoded.payload, (AgentTurnRecord, ToolCallRecord)) else event.actor_id
            communication = self.communication(event, decoded.payload, sequence, codec) if decoded else False
            if event.type == "core.decided":
                decision = event.payload_json["engine_event"]["fields"]["payload"]["fields"]
                compact["content_key"] = self.content({k: v for k, v in decision.items() if k != "views"})
                compact["observation_snapshots"] = "archived"
            elif event.type.startswith("core.") and not communication:
                compact["content_key"] = self.content(event.payload_json)
            self.records.append(AnalysisRecord(namespace="core", kind="event", entity_id=event.id,
                time_us=event.sim_time_us, source_commit_seq=sequence, actor_id=actor_id, payload=compact))
            if event.type != "core.round_metrics":
                continue
            batch = decoded.payload
            if not isinstance(batch, RoundMetrics):
                raise ValueError("Invalid round metric event")
            for sample in batch.samples:
                self.round_sample(sample, batch.round_index, event, sequence)

    def communication(self, event, payload, sequence, codec):
        from quorum.core.delivery import DeliveryEnvelope, DeliveryOutcome
        from quorum.core.spaces import ProjectedItem, SourceItem

        metadata = None
        space_id = None
        if isinstance(payload, DeliveryEnvelope):
            metadata = dict(message_id=payload.message_id, sender_id=payload.sender_id,
                recipient_ids=list(payload.recipient_ids), channel=payload.channel, available_at=payload.available_at,
                content_key=self.content(codec.encode(payload.payload), subject_id=payload.stream_key),
                stage="published", stream_key=payload.stream_key)
            self.messages[payload.message_id] = metadata
        elif isinstance(payload, SourceItem):
            space_id = payload.space_id
            metadata = dict(source_id=payload.source_id, origin=payload.origin, stage="source", kind=payload.kind,
                content_key=self.content(codec.encode(payload.payload), subject_id=space_id))
        elif isinstance(payload, ProjectedItem):
            space_id = payload.item.space_id
            metadata = dict(item_id=payload.item.item_id, source_id=payload.source_id, parent_id=payload.parent_id,
                route_id=payload.route_id, route_version=payload.route_version, visible_at=payload.item.visible_at,
                stage="projected", content_key=self.content(codec.encode(payload.item.payload), subject_id=space_id))
            self.messages[payload.item.item_id] = {**metadata, "sender_id": "information_spaces", "space_id": space_id,
                "recipient_ids": self.spaces[space_id]["readers"]}
        elif isinstance(payload, DeliveryOutcome):
            message = self.messages.get(payload.message_id, {})
            for recipient in message.get("recipient_ids", []):
                self.records.append(AnalysisRecord(namespace="core", kind="delivery", entity_id=f"{event.id}:{recipient}",
                    time_us=event.sim_time_us, source_commit_seq=sequence, actor_id=recipient, space_id=message.get("space_id"),
                    payload=dict(message_id=payload.message_id, delivered=payload.delivered, reason_code=payload.reason_code,
                        content_key=message.get("content_key"), sender_id=message.get("sender_id"), event_id=event.id)))
            return True
        if metadata is None:
            return False
        self.records.append(AnalysisRecord(namespace="core", kind="communication", entity_id=event.id,
            time_us=event.sim_time_us, source_commit_seq=sequence, actor_id=event.actor_id, space_id=space_id,
            payload={**metadata, "event_id": event.id}))
        return True

    def round_sample(self, sample: RoundMetric, round_index, event, sequence):
        definition = dict(key=sample.key, label=sample.label, units=sample.units,
            metric_version=sample.metric_version, description=sample.description, participant=sample.participant)
        if sample.key in self.definitions and self.definitions[sample.key] != definition:
            raise ValueError("Round metric definition changed during run")
        self.definitions[sample.key] = definition
        self.metrics.append(MetricSample(metric_key=sample.key, metric_version=sample.metric_version,
            time_us=event.sim_time_us, source_commit_seq=sequence, participant=sample.participant,
            units=sample.units, value=sample.value, missing_reason=sample.missing_reason,
            expected_low=sample.expected_low, expected_high=sample.expected_high,
            explanation=sample.explanation, round_index=round_index, event_id=event.id))

    def finish(self, engine, artifacts, sequence, commit_hash, *, pack_records=None):
        sources = {}
        for description in self.plugin.series(self.run["config_json"]):
            if description.key in self.definitions:
                self.definitions[description.key] = declared_series_metadata(self.definitions[description.key], description)
                continue
            name = description.artifact or "final_state.json"
            if name not in artifacts:
                continue
            if name not in sources:
                sources[name] = json.loads(artifacts[name])
            points = self.plugin.series_points(sources[name], description.key)
            if points is None:
                continue
            self.definitions[description.key] = description.model_dump()
            self.metrics.extend(MetricSample(metric_key=description.key, metric_version=description.metric_version,
                participant=description.participant, units=description.units, source_commit_seq=sequence,
                time_us=p["time_us"], value=p["value"]) for p in points)
        pack_records = list(self.plugin.analysis_records(engine) if pack_records is None else pack_records)
        if any(r.namespace == "core" or r.namespace.startswith("core.") for r in pack_records):
            raise ValueError("Pack analysis cannot use the framework namespace")
        records = self.records + pack_records
        snapshot = json.loads(artifacts["final_state.json"])
        records.extend(AnalysisRecord(namespace=self.run["config_json"]["scenario"], kind="state_fact",
            entity_id=f"{fact.subject or ''}:{fact.key}", actor_id=fact.subject, time_us=engine.scheduler.time_us,
            source_commit_seq=sequence, payload=fact.model_dump())
            for fact in self.plugin.state_facts(snapshot, self.run["config_json"]))
        records.extend(AnalysisRecord(namespace="core", kind="model_call", entity_id=row["id"], actor_id=row["actor_id"],
            time_us=time_us, source_commit_seq=min(source, sequence), payload={**row, "committed": source <= sequence})
            for row, source, time_us in self.models)
        spaces = self.run["config_json"].get("engine", {}).get("information_spaces") or {}
        records.extend(AnalysisRecord(namespace="core", kind="information_space", entity_id=space["space_id"],
            time_us=0, source_commit_seq=0, space_id=space["space_id"], payload=space) for space in spaces.get("spaces", []))
        records.extend(AnalysisRecord(namespace="core", kind="information_route", entity_id=route["route_id"],
            time_us=0, source_commit_seq=0, payload=route) for route in spaces.get("routes", []))
        records.extend(AnalysisRecord(namespace="core", kind="metric_definition", entity_id=key,
            time_us=0, source_commit_seq=sequence, payload=value) for key, value in self.definitions.items())
        return AnalysisDocument(run_id=self.run["id"], source_commit_seq=sequence,
            source_commit_hash=commit_hash, records=records, metrics=self.metrics, contents=list(self.contents.values()),
            artifacts=[name for name in ("result.json", "metrics.json", *self.plugin.critical_artifacts(self.run["config_json"]))
                if name in artifacts]).model_dump()
