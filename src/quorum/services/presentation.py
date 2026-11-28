"""Resolve compatible optional presentation without importing a domain pack."""
from typing import Any

from quorum.core.extensions import ScenarioPlugin, load_plugin
from quorum.core.presentation import EventSection, EventSummary, ScenarioPresentation


def event_summary(event: dict[str, Any], config: dict[str, Any]) -> dict[str, Any] | None:
    """Interpret framework envelopes, delegating all domain meaning to the pack."""
    try:
        plugin = load_plugin(config["scenario"])
        envelope = event.get("payload_json", {}).get("engine_event", {})
        if envelope.get("version") != 1:
            return None
        encoded = envelope.get("fields", {}).get("payload", {})
        if encoded.get("version") != 1:
            return None
        payload = encoded.get("fields", {})
        kind = event["type"]
        summary = plugin.event_summary(kind, payload, config)
        if summary is None and kind == "core.decided":
            actors = payload.get("actor_order", {}).get("tuple", [])
            requests = payload.get("requests", {}).get("tuple", [])
            items = []
            sections = []
            views = payload.get("views", {}).get("tuple", [])
            for view in views[:20]:
                observed = plugin.event_summary("core.agent_view", view.get("fields", {}), config)
                if observed:
                    sections.append(EventSection(title=observed.title, fields=observed.fields, items=observed.items))
            for request in requests[:50]:
                fields = request.get("fields", {})
                action = plugin.event_summary(fields.get("kind", ""), fields.get("payload", {}).get("fields", {}), config)
                text = action.title if action else fields.get("kind", "Unknown action")
                if action and action.fields:
                    text += " · " + " · ".join(f"{k}: {v}" for k, v in action.fields.items())
                items.append(f"{fields.get('actor_id') or 'Unspecified actor'}: {text}")
            if not requests:
                items.append("No actions proposed at this decision. This does not establish why an agent did not act.")
            if len(requests) > 50:
                items.append(f"Showing 50 of {len(requests)} proposals; full list in the raw record.")
            summary = EventSummary(title="Agent decision", fields={
                "Decision order": ", ".join(str(a) for a in actors[:50]),
                "Proposed actions": str(len(requests)),
                "Agent observations": str(len(payload.get("views", {}).get("tuple", []))),
                "Policy issues": str(len(payload.get("events", {}).get("tuple", []))),
                "Meaning": "Proposals only; later events record acceptance and execution.",
            }, items=tuple(items), sections=tuple(sections))
        if summary is None:
            # Unknown packs/events still get useful scalar fields, without codec metadata.
            fields = {k.replace("_", " ").capitalize(): str(v) for k, v in payload.items()
                      if v is not None and isinstance(v, (str, int, float, bool))}
            summary = EventSummary(title=kind, fields=dict(list(fields.items())[:20]))
        return EventSummary.model_validate(summary).model_dump()
    except (ValueError, TypeError, KeyError, AttributeError):
        return None  # Interpretation must never prevent access to the original evidence.


def presentation_for(experiment: dict[str, Any], runs: list[dict[str, Any]]) -> tuple[ScenarioPlugin | None, ScenarioPresentation | None]:
    try:
        plugin = load_plugin(experiment["scenario"])
    except ValueError:
        return None, None
    description = plugin.presentation()
    if (description is None or experiment["scenario_version"] not in description.scenario_versions
            or any(r.get("config_json", {}).get("scenario") != experiment["scenario"] for r in runs)):
        return None, None
    return plugin, description
