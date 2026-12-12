"""Local positive control and counterfactuals for native encoder-state transfer."""
import argparse
import json
from pathlib import Path

import torch

from quorum.core.local_t5 import LocalT5
from quorum.core.space_config import InformationSpaceConfig
from quorum.core.space_runtime import publish
from quorum.core.spaces import SpaceState, SpaceWrite
from quorum.core.state_transfer import StateTransfer
from quorum.packs.communication.plugin import WORDS


def donor_prompt(word: str) -> str:
    return f"Answer with one word. What color is the {word} box?"


def run(checkpoint: Path, output: Path, representation: str) -> list[dict]:
    torch.set_num_threads(2)
    model = LocalT5(checkpoint)
    output.mkdir(parents=True, exist_ok=False)
    transfer = StateTransfer(model, output / "artifacts", frozenset({"sender"}), frozenset({"receiver"}))
    topology = InformationSpaceConfig.model_validate({"spaces": [{"space_id": "shared",
        "writers": ["sender"], "readers": ["receiver"], "object_formats": [representation]}]}).topology()
    rows = []
    for i, word in enumerate(WORDS):
        ref = transfer.export("sender", donor_prompt(word), representation)
        _, _, projected = publish(SpaceState(topology=topology), SpaceWrite(space_id="shared", kind=representation,
            payload=transfer.publication("sender", ref.handle)), "sender", str(i), 0, 0, transfer.verify)
        for treatment in ("intact", "zero", "random", "unrelated", "missing", "disabled"):
            if treatment != "missing":
                transfer.stage("receiver", projected.item.item_id, (projected.item,), model.mechanisms()[representation][0])
            donor = WORDS[(i + 1) % len(WORDS)]
            answer = transfer.infer("receiver", "What color is the box?", treatment, donor_prompt(donor))
            rows.append(dict(word=word, treatment=treatment, answer=answer, donor=donor,
                             correct=answer.lower().strip(". ") == word, bytes=ref.size_bytes))
    (output / "results.json").write_text(json.dumps(rows, indent=2))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--representation", required=True)
    args = parser.parse_args()
    rows = run(args.checkpoint, args.output, args.representation)
    print({t: sum(r["correct"] for r in rows if r["treatment"] == t) for t in dict.fromkeys(r["treatment"] for r in rows)})
