"""Resolve compatible optional presentation without importing a domain pack."""
from typing import Any

from quorum.core.extensions import ScenarioPlugin, load_plugin
from quorum.core.presentation import (
    EventSection,
    EventSummary,
    MetricDescription,
    ScenarioPresentation,
    readable_time,
)


def space_details(space: dict[str, Any]) -> dict[str, Any]:
    """Advertised statements only; actual processing stays in route evidence."""
    return {"space_id": space["space_id"], "description": space.get("description", ""),
            "advertised_capabilities": space.get("advertised_capabilities", {})}


def space_description_fields(space: dict[str, Any]) -> dict[str, str]:
    return {"Space description": space.get("description") or "No description recorded.",
            **{"Advertised " + key: value for key, value in space.get("advertised_capabilities", {}).items() if value}}


def agent_summary(payload: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Describe access separately from the contents of the recorded agent view."""
    plugin = load_plugin(config["scenario"])
    summary = plugin.event_summary("core.agent_view", payload, config) or EventSummary(title="Recorded agent observations")
    sections = list(summary.sections)
    messages = [*payload.get("public_data", {}).get("tuple", []), *payload.get("private_data", {}).get("tuple", [])]
    actor = payload.get("actor_id")
    spaces = (config.get("engine", {}).get("information_spaces") or {}).get("spaces", [])
    accessible = [s for s in spaces if actor in s.get("readers", []) or actor in s.get("writers", [])]
    for space in accessible:
        can_read = actor in space.get("readers", [])
        received = [m.get("fields", {}) for m in messages if m.get("type") == "quorum.core.spaces.SpaceItem"
                    and m.get("fields", {}).get("space_id") == space["space_id"]]
        sections.append(EventSection(title="Information space · " + space["space_id"], fields={
            **space_description_fields(space),
            "Visibility": space["kind"].capitalize(),
            "Access": "Read and write" if can_read and actor in space.get("writers", []) else "Read" if can_read else "Write only",
            "Readers": ", ".join(space.get("readers", [])) or "None",
            "Recorded messages": str(len(received)),
        }, items=("Configured access does not establish receipt. Only messages in this recorded view are shown.",)))
        for item in received[:10]:
            description = event_summary({"type": item["kind"], "payload_json": {"engine_event": {
                "version": 1, "fields": {"payload": item.get("payload", {})}}}}, config)
            sections.append(EventSection(title=space["space_id"] + " · " + (description["title"] if description else item["kind"]),
                fields={"Available at": readable_time(item["visible_at"], config.get("engine", {}).get("end_time_us", 0)),
                        **(description["fields"] if description else {})},
                items=tuple(description["items"]) if description else ("No pack summary is available; inspect the full recorded observations.",)))
            if description:
                sections.extend(EventSection.model_validate(s) for s in description.get("sections", ()))
        if len(received) > 10:
            sections.append(EventSection(title=space["space_id"], items=(f"Showing 10 of {len(received)} messages; full contents are in recorded observations.",)))
    if not accessible:
        sections.append(EventSection(title="Information access", fields={
            "Public inputs in this view": str(len(payload.get("public_data", {}).get("tuple", []))),
            "Private inputs in this view": str(len(payload.get("private_data", {}).get("tuple", []))),
        }, items=(
            "No named information spaces are configured for this agent. Recorded public and private inputs are shown below; these may include direct observations rather than delivered messages.",)))
    receipts = [m["fields"] for m in messages if m.get("type") == "quorum.core.agents.CommandReceipt"]
    if receipts:
        items = []
        for receipt in receipts[-10:]:
            try:
                action = plugin.event_summary(receipt["kind"], {}, config)
            except (ValueError, TypeError, KeyError, AttributeError):
                action = None
            items.append(f"{action.title if action else receipt['kind']}: {'accepted' if receipt['accepted'] else 'rejected'}"
                         + (f" — {receipt['reason']}" if receipt.get("reason") else ""))
        sections.append(EventSection(title="Received action confirmations", items=tuple(items)))
    return summary.model_copy(update={"sections": tuple(sections)}).model_dump()


def delivery_summary(event: dict[str, Any], publication: dict[str, Any]) -> dict[str, Any] | None:
    """Put recorded message content beside its delivery outcome, without domain knowledge."""
    current, original = event.get("presentation"), publication.get("presentation")
    if not current or not original:
        return current
    payload = publication.get("payload_json", {}).get("engine_event", {}).get("fields", {}).get("payload", {}).get("fields", {})
    names = payload.get("recipient_ids", {}).get("tuple", original.get("participants", ()))
    recipients = ", ".join(names[:3]) + (f" + {len(names) - 3} others" if len(names) > 3 else "")
    return {**current,
        "title": current["title"] + " · " + original["title"] + (" → " + recipients if recipients else ""),
        "fields": {"Content": original["title"], **({"Recipients": ", ".join(names)} if names else {}),
                   **original.get("fields", {}), **current["fields"]},
        "items": original.get("items", ()), "sections": original.get("sections", ()),
        "participants": names, "space": original.get("space"), "scope": original.get("scope", current["scope"]),
        "space_details": original.get("space_details", ()),
        "routine": bool(original.get("routine")) if event["type"] == "core.delivered" else False}


def event_summary(event: dict[str, Any], config: dict[str, Any], plugin=None) -> dict[str, Any] | None:
    """Interpret framework envelopes, delegating all domain meaning to the pack."""
    try:
        plugin = plugin or load_plugin(config["scenario"])
        envelope = event.get("payload_json", {}).get("engine_event", {})
        if envelope.get("version") != 1:
            return None
        encoded = envelope.get("fields", {}).get("payload", {})
        if encoded.get("version") not in getattr(plugin, "presentation_payload_versions", {}).get(event["type"], (1,)):
            return None
        payload = encoded.get("fields", {})
        if encoded.get("type") == "quorum.core.spaces.RedactedPayload":
            payload = {f["fields"]["name"]: f["fields"]["value"] for f in payload.get("fields", {}).get("tuple", [])}
        kind = event["type"]
        summary = plugin.event_summary(kind, payload, config)
        if kind in {"core.agent_turn", "core.tool_call"}:
            tool = kind == "core.tool_call"
            summary = EventSummary(title=("Tool · " + str(payload.get("name")) if tool else "Agent turn")
                + " · " + str(payload.get("status")), category="Decision",
                participants=(str(payload.get("actor_id")),), fields={
                    "Status": str(payload.get("status")), "Agent": str(payload.get("actor_id")),
                    **({"Error": str(payload["error"])} if payload.get("error") else {}),
                    **({"Effect": "Staged proposal; execution is recorded separately"} if payload.get("status") == "proposed" else {})})
        if summary is None and kind == "core.round_metrics":
            sections = []
            for encoded_sample in payload.get("samples", {}).get("tuple", []):
                sample = encoded_sample["fields"]
                sections.append(EventSection(title=sample["label"], fields={
                    "Value": f"{sample['value']} {sample['units']}" if sample["value"] is not None else sample["missing_reason"],
                    **({"Expected range": f"{sample['expected_low']}–{sample['expected_high']} {sample['units']}"} if sample["expected_low"] is not None else {}),
                }, items=(sample["description"], sample["explanation"])))
            summary = EventSummary(title=f"Round {payload['round_index']} measurements", category="Measurement",
                fields={"Boundary": "Before this round's proposed actions execute"}, sections=tuple(sections),
                participants=tuple(dict.fromkeys(s["fields"]["participant"] for s in payload.get("samples", {}).get("tuple", []) if s["fields"].get("participant"))))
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
            summary = EventSummary(title="Information routed" if kind == "core.space_projected" and payload.get("route_id") else "Information published to space",
                routine=bool(description and description.routine),
                category="Information", space=space_id, participants=readers,
                scope=("Private to " if space.get("kind") == "private" else "Shared with ") + ", ".join(readers) if readers else "Researcher-only source",
                fields={**(description.fields if description else {}), "Space": str(space_id), "Content type": str(item.get("kind", "")),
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
            issues = [e for e in payload.get("events", {}).get("tuple", [])
                      if e.get("fields", {}).get("kind") == "core.agent_issue"]
            for issue in issues[:20]:
                issue_payload = issue.get("fields", {}).get("payload", {}).get("fields", {})
                items.append(f"Policy issue for {issue_payload.get('actor_id', 'unspecified actor')}: {issue_payload.get('reason_code', 'see technical evidence')}")
            if len(requests) > 50:
                items.append(f"Showing 50 of {len(requests)} proposals; full list in the raw record.")
            summary = EventSummary(title="Agent decision", fields={
                "Decision order": ", ".join(str(a) for a in actors[:50]),
                "Proposed actions": str(len(requests)),
                "Agent observations": str(len(payload.get("views", {}).get("tuple", []))),
                "Policy issues": str(len(issues)),
                "Meaning": "Proposals only; later events record acceptance and execution.",
            }, items=tuple(items), sections=tuple(sections), category="Decision", participants=tuple(actors))
        if kind in {"core.publish", "core.delivered", "core.delivery_skipped", "core.held", "core.agent_issue", "rejected"}:
            titles = {"core.publish": "Information published", "core.delivered": "Information delivered",
                      "core.delivery_skipped": "Information delivery skipped", "core.held": "Information hold outcome",
                      "core.agent_issue": "Agent policy issue", "rejected": "Action rejected"}
            if summary is None:
                useful = {k.replace("_", " ").capitalize(): str(payload[k]) for k in
                          ("delivered", "applied", "reason_code", "reason", "channel", "available_at") if k in payload}
                if kind == "core.delivered" and payload.get("delivered") is True:
                    useful.pop("Delivered", None)
                    if useful.get("Reason code") == "delivered":
                        useful.pop("Reason code")
                    useful = {"Delivery": "Delivered", **useful}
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
        spaces = (config.get("engine", {}).get("information_spaces") or {}).get("spaces", [])
        item = payload.get("item", {}).get("fields", {}) if kind == "core.space_projected" else payload
        wrapped = payload.get("payload", {})
        if isinstance(wrapped, dict) and wrapped.get("type") == "quorum.core.spaces.SpaceItem":
            item = wrapped.get("fields", {})
        if kind == "core.tool_call":
            import json
            try:
                arguments = json.loads(payload.get("arguments_json", "{}"))
                if isinstance(arguments, dict):
                    item = arguments
            except (ValueError, TypeError):
                pass
        ids = {summary.space, item.get("space_id")}
        if kind == "core.space_projected" and payload.get("route_id"):
            route: dict[str, Any] = next((r for r in (config.get("engine", {}).get("information_spaces") or {}).get("routes", [])
                          if r["route_id"] == payload["route_id"] and r.get("version", 1) == payload.get("route_version")), {})
            ids.add(route.get("source"))
        details = tuple(space_details(s) for s in spaces if s["space_id"] in ids)
        if details:
            summary = summary.model_copy(update={"space_details": details, "space": summary.space or item.get("space_id")})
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


def outcome_metrics(plugin: ScenarioPlugin | None, presentation: ScenarioPresentation,
                    config: dict[str, Any]) -> tuple[MetricDescription, ...]:
    """Optional pack-owned applicability; older packs retain all declared metrics."""
    select = getattr(plugin, "applicable_metrics", None)
    keys = select(config) if select else None
    return tuple(m for m in presentation.metrics if keys is None or m.key in keys)
