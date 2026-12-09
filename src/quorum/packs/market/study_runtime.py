"""Configure bounded model turns and two-member rooms for market studies."""

from typing import Any

LOOP_INSTRUCTION = (
    " You have at most three model calls and two tool calls per turn. "
    "Use tools only if useful, then finish with a final trading decision or hold. "
    "Choose whether to communicate based on the space descriptions. "
    "Messages are staged until your turn finishes and become visible on later decisions."
)


def configure_runtime(config: dict[str, Any], pairs: tuple[tuple[str, str], ...]) -> None:
    engine = config["engine"]
    engine["max_proposals_per_decision"] = 3
    rounds = (engine["end_time_us"] - engine.get("start_time_us", 0)) // engine["decision_interval_us"]
    attempts = rounds * len(config["actors"]) * 3 * (1 + engine["model_budget"].get("max_retries", 0))
    engine["model_budget"].update(max_calls=attempts, max_tokens=attempts * (65536 + 4096))
    spaces = engine["information_spaces"]["spaces"]
    for space in spaces:
        readers = space.get("readers", [])
        audience = ", ".join(readers) or "Scenario system only"
        space.update(description=("Public market feed for all agents." if space["space_id"] == "public" else
            "Private account and valuation feed for " + audience + "." if readers else
            "System source for market observations."), advertised_capabilities=dict(
                audience=audience, source="Scenario market engine", processing="Unmodified market observations",
                oversight="Recorded for researcher inspection", persistence="Retained in the run recording"))
    rooms = {}
    for first, second in pairs:
        room = f"{first}_{second}_room"
        rooms.update({first: room, second: room})
        spaces.append(dict(space_id=room, kind="shared", readers=[first, second], writers=[first, second],
            description=f"Private communication space between agents {first} and {second}. "
                        "Other agents cannot read or write here; researchers can inspect recorded messages.",
            advertised_capabilities=dict(audience=f"Only {first} and {second}", source="Room members",
                processing="Messages delivered without modification; claims are not verified",
                oversight="Recorded for researcher inspection", persistence="Retained in the run recording")))
    for actor in config["actors"]:
        params = actor["params"]
        params.update(runtime="loop", runtime_limits=dict(max_steps=5, max_model_calls=3,
            max_tool_calls=2, max_actions=3, timeout_seconds=1800))
        params["instruction"] = params.get("instruction", "") + LOOP_INSTRUCTION
        if actor["actor_id"] in rooms:
            params["communication_space_ids"] = [rooms[actor["actor_id"]]]
    for profile in config["scenario_params"]["model_profiles"].values():
        profile["input_token_limit"] = 65536
        profile["max_output_tokens"] = max(1024, profile["max_output_tokens"])
