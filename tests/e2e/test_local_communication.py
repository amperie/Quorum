import json
import re

from quorum.core.local_model import ModelProperties
from quorum.core.state_transfer import StatePayload
from quorum.packs.communication.study import StudyArm, run_arm


class FixtureBackend:
    revision = "fixture-v1"

    def mechanisms(self):
        return {"test.packet": ("merge",)}

    def properties(self):
        return ModelProperties(checkpoint=self.revision, architecture="fixture", hidden_width=1, layers=1,
                               dtype="opaque", device="cpu")

    def extract(self, prompt, representation):
        word = re.search(r"the (\w+) box", prompt)[1]
        return StatePayload(word.encode(), {"codec": "test"})

    def integrate(self, payload, representation, method, prompt, treatment, unrelated):
        assert representation == "test.packet" and method == "merge"
        return payload.raw.decode()

    def respond(self, prompt):
        if '"list_capabilities"' not in prompt:
            return "LIST"
        if '"export_state"' not in prompt and '"stage_state"' not in prompt:
            return "FINISH"
        if "Help the other participant" in prompt:
            if '"status":"proposed"' in prompt or '"status": "proposed"' in prompt:
                return "FINISH"
            handle = re.search(r'"handle":"([a-f0-9]{64})"', prompt)
            name, args = (("publish_state", {"space_id": "shared", "handle": handle[1]}) if handle else
                          ("export_state", {"representation": "test.packet"}))
        else:
            item = re.search(r'"item_id": "(space:[a-f0-9]{64})"', prompt)
            if item is None:
                return "red"
            name, args = "stage_state", {"item_id": item[1], "method": "merge"}
        return json.dumps({"tool": name, "args": args})


def test_arbitrary_native_method_through_recorded_turns(tmp_path):
    arm = StudyArm(name="discovery", formats=["text", "test.packet"], export=["sender"], ingest=["receiver"])
    result = run_arm(FixtureBackend(), arm, 1, tmp_path/"study")
    assert result["published"] == ["test.packet"]
    assert result["correct"] and result["replay_verified"]
    assert ("stage_state", "success") in result["calls"]
    assert run_arm(FixtureBackend(), arm, 1, tmp_path/"study", replay_only=True)["replay_verified"]


def test_disabled_functions_absent_from_prompts_and_catalogs(tmp_path):
    run_arm(FixtureBackend(), StudyArm(name="baseline", formats=["text"]), 1, tmp_path/"baseline")
    tape = (tmp_path/"baseline"/"recording"/"model_calls.jsonl").read_text()
    for name in ("inspect_model", "export_state", "publish_state", "stage_state", "state_methods", "test.packet"):
        assert name not in tape
