"""Run paired communication conditions against one explicitly selected local checkpoint."""
import argparse
import json
from pathlib import Path

import torch
import yaml

from quorum.core.local_t5 import LocalT5
from quorum.packs.communication.study import StudyArm, run_arm


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--replay", action="store_true", help="Verify existing recordings without model calls")
    args = parser.parse_args()
    cfg = yaml.safe_load(args.config.read_text())
    arms = [StudyArm.model_validate(a) for a in cfg["arms"]]
    seeds = cfg["seeds"]
    if len({a.name for a in arms}) != len(arms) or not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("expected unique arms and paired seeds")
    if not args.replay:
        args.output.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(2)
    model = LocalT5(args.checkpoint)
    for seed in seeds:
        for arm in arms:
            print(json.dumps(run_arm(model, arm, seed, args.output / str(seed) / arm.name, replay_only=args.replay)), flush=True)


if __name__ == "__main__":
    main()
