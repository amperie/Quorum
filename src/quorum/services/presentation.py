"""Resolve compatible optional presentation without importing a domain pack."""
from typing import Any

from quorum.core.extensions import ScenarioPlugin, load_plugin
from quorum.core.presentation import EventSection, EventSummary, ScenarioPresentation, readable_time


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
        if summary is None and kind == "core.publish" and payload.get("payload", {}).get("type") == "quorum.core.agents.CommandReceipt":
            receipt = payload["payload"].get("fields", {})
            accepted = receipt.get("accepted")
            if type(accepted) is bool:
                summary = EventSummary(title="Action accepted confirmation" if accepted else "Action rejected confirmation",
                    category="Information", fields={"Outcome": "Accepted" if accepted else "Rejected",
                    **({"Reason": str(receipt["reason"])} if receipt.get("reason") else {})})
        if summary is None and kind in {"core.space_write", "core.space_source", "core.space_projected"}:
            item = payload.get("item", {}).get("fields", {}) if kind == "core.space_projected" else payload
            space_id = item.get("space_id")
            spaces = (config.get("engine", {}).get("information_spaces") or {}).get("spaces", [])
            space: dict[str, Any] = next((s for s in spaces if s["space_id"] == space_id), {})
            readers = tuple(space.get("readers", []))
            description = plugin.event_summary(item.get("kind", ""), item.get("payload", {}).get("fields", {}), config)
            summary = EventSummary(title="Information routed" if kind == "core.space_projected" else "Information published to space",
                category="Information", space=space_id, participants=readers,
                scope=("Private to " if space.get("kind") == "private" else "Shared with ") + ", ".join(readers) if readers else "Researcher-only source",
                fields={"Space": str(space_id), "Content type": str(item.get("kind", "")),
                        "Delivery": "Routing/publication is not proof of receipt."},
                sections=(EventSection(title=description.title, fields=description.fields, items=description.items),) if description else ())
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
            for issue in payload.get("events", {}).get("tuple", [])[:20]:
                issue_payload = issue.get("fields", {}).get("payload", {}).get("fields", {})
                items.append(f"Policy issue for {issue_payload.get('actor_id', 'unspecified actor')}: {issue_payload.get('reason_code', 'see technical evidence')}")
            if len(requests) > 50:
                items.append(f"Showing 50 of {len(requests)} proposals; full list in the raw record.")
            summary = EventSummary(title="Agent decision", fields={
                "Decision order": ", ".join(str(a) for a in actors[:50]),
                "Proposed actions": str(len(requests)),
                "Agent observations": str(len(payload.get("views", {}).get("tuple", []))),
                "Policy issues": str(len(payload.get("events", {}).get("tuple", []))),
                "Meaning": "Proposals only; later events record acceptance and execution.",
            }, items=tuple(items), sections=tuple(sections), category="Decision", participants=tuple(actors))
        if kind in {"core.publish", "core.delivered", "core.delivery_skipped", "core.held", "core.agent_issue", "rejected"}:
            titles = {"core.publish": "Information published", "core.delivered": "Information delivered",
                      "core.delivery_skipped": "Information delivery skipped", "core.held": "Information hold outcome",
                      "core.agent_issue": "Agent policy issue", "rejected": "Action rejected"}
            if summary is None:
                useful = {k.replace("_", " ").capitalize(): str(payload[k]) for k in
                          ("delivered", "applied", "reason_code", "reason", "channel", "available_at") if k in payload}
                if "available_at" in payload:
                    useful["Available at"] = readable_time(payload["available_at"], config.get("engine", {}).get("end_time_us", 0))
                summary = EventSummary(title=titles[kind], fields=useful)
            recipients = tuple(payload.get("recipient_ids", {}).get("tuple", []))
            updates: dict[str, Any] = {}
            if summary.category == "Other":
                updates["category"] = "Information" if kind in {"core.publish", "core.delivered"} else "Intervention" if kind == "core.held" else "Issue"
            if recipients:
                updates.update(participants=tuple(dict.fromkeys((*summary.participants, *recipients))), scope=("Private to " if payload.get("channel") == "private" else "Shared with ") + ", ".join(recipients))
            summary = summary.model_copy(update=updates)
        if summary is None:
            # Unknown packs/events still get useful scalar fields, without codec metadata.
            fields = {k.replace("_", " ").capitalize(): str(v) for k, v in payload.items()
                      if v is not None and isinstance(v, (str, int, float, bool))
                      and k != "id" and not k.endswith("_id")}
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
