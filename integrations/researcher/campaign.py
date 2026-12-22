"""Run from the Researcher environment with its checkout on PYTHONPATH."""

import argparse
import json
import os
from pathlib import Path

from core.utils.profile_loader import load_profile
from researcher.sdk import run

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--profile", default="quorum_market")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--scripted-only", action="store_true")
    selection.add_argument("--paired-only", action="store_true")
    args = parser.parse_args()
    os.environ["RESEARCHER_PROFILES"] = str(HERE / "profiles")
    profile = load_profile(args.profile)
    spec = profile["auction"]
    arms = ["scripted"] if args.scripted_only else spec["arms"]
    if args.paired_only:
        arms = [arm for arm in arms if arm != "scripted"]
    directory = args.output.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    campaign = {
        "api": "researcher/1",
        "providers": {"quorum": profile["experiment_adapter"]["manifest"]},
        "steps": [
            {
                "provider": "quorum",
                "method": "trial",
                "config": {
                    "arm": arm,
                    "seed": spec["seed"],
                    "model_profile": spec.get("model_profile"),
                    **({"rounds": spec["rounds"]} if "rounds" in spec else {}),
                },
            }
            for arm in arms
        ],
    }
    path = directory / "campaign.json"
    if path.exists() and json.loads(path.read_text()) != campaign:
        raise ValueError("Existing campaign differs")
    path.write_text(json.dumps(campaign, indent=2))
    result = run(path, directory / "campaign.sqlite")
    (directory / "results.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
