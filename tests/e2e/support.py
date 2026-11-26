"""Subprocess harness and independent checks of persisted evidence."""
import csv
import hashlib
import json
import os
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import yaml

from quorum.core.config import RunConfig
from quorum.runner import build_engine

ROOT = Path(__file__).resolve().parents[2]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def config(name):
    return yaml.safe_load((ROOT / "configs" / name).read_text(encoding="utf-8"))


class Harness:
    def __init__(self, root, label):
        self.root = root
        root.mkdir(parents=True, exist_ok=False)
        (root / "case.txt").write_text(label, encoding="utf-8")
        self.guard = root / "offline"
        self.guard.mkdir()
        (self.guard / "sitecustomize.py").write_text(
            "import sys\ndef guard(event, args):\n"
            "    if event in {'socket.connect', 'socket.getaddrinfo', 'socket.bind'}:\n"
            "        raise RuntimeError('E2E network access forbidden')\n"
            "sys.addaudithook(guard)\n", encoding="utf-8")
        self.calls = 0

    def command(self, *args, expected=0, driver=False, hash_seed="1", timeout=900):
        self.calls += 1
        executable = [str(ROOT / "tests/e2e/market_driver.py")] if driver else ["-m", "quorum"]
        argv = [sys.executable, *executable, *map(str, args)]
        env = dict(os.environ, PYTHONHASHSEED=hash_seed, PYTHONDONTWRITEBYTECODE="1",
                   PYTHONPATH=os.pathsep.join([str(self.guard), str(ROOT / "src")]))
        result = subprocess.run(argv, cwd=ROOT, env=env, text=True, encoding="utf-8",
                                capture_output=True, timeout=timeout)
        (self.root / f"command-{self.calls:03}.json").write_text(json.dumps({
            "argv": argv, "exit_code": result.returncode, "stdout": result.stdout,
            "stderr": result.stderr, "hash_seed": hash_seed}, indent=2), encoding="utf-8")
        assert result.returncode == expected, result.stdout + result.stderr
        return result

    def input(self, data, name="config"):
        path = self.root / (name + ".yaml")
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        return path

    def run(self, data, name="run", expected=0, driver=False):
        source = self.input(data, name + "-input")
        output = self.root / name
        if driver:
            self.command("run", source, output, expected=expected, driver=True)
        else:
            self.command("validate", "--config", source, "--output", output)
            assert not output.exists()
            self.command("run", "--config", source, "--output", output, expected=expected)
        run = Evidence(output, driver=driver)
        run.check()
        self.replay(run, expected=expected, driver=driver)
        return run

    def replay(self, run, expected=0, driver=False):
        args = ("replay", run.path) if driver else ("replay", "--run", run.path)
        result = self.command(*args, expected=expected, driver=driver, hash_seed="987")
        data = json.loads(result.stdout)
        assert data["replay_verified"] is True
        assert data["final_hash"] == run.manifest["result"]["fields"]["final_hash"]


class Evidence:
    def __init__(self, path, driver=False):
        self.path = path
        self.manifest = read_json(path / "manifest.json")
        inputs = self.manifest["inputs"]
        self.config = inputs["config"] if driver else inputs
        self.codec = build_engine(RunConfig.model_validate(self.config), recorded=()).registry.codec
        self.commits = self.chain("commits")
        self.models = self.chain("model_calls")
        self.events = [self.codec.loads(line) for line in (path / "events.jsonl").read_text(encoding="utf-8").splitlines()]

    def chain(self, name):
        values = []
        previous = "0" * 64
        for index, line in enumerate((self.path / (name + ".jsonl")).read_text(encoding="utf-8").splitlines()):
            row = json.loads(line)
            assert row["index"] == index and row["previous_hash"] == previous
            body = {k: row[k] for k in ("index", "previous_hash", "payload")}
            encoded = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
            assert row["hash"] == hashlib.sha256(encoded.encode()).hexdigest()
            previous = row["hash"]
            values.append(self.codec.decode(row["payload"]))
        prefix = "commit" if name == "commits" else "model"
        assert self.manifest[prefix + "_head"] == previous
        assert self.manifest[prefix + "_count"] == len(values)
        return values

    def check(self):
        result = self.codec.decode(self.manifest["result"])
        assert result.status == self.manifest["status"]
        assert self.codec.loads((self.path / "result.json").read_text(encoding="utf-8")) == result
        assert [c.sequence for c in self.commits] == list(range(len(self.commits)))
        ordering = [(c.command.due_time_us, c.command.phase, c.command.sequence) for c in self.commits]
        assert ordering == sorted(ordering)
        assert all(c.command.due_time_us < self.config["engine"]["end_time_us"] for c in self.commits)
        assert len({c.command.command_id for c in self.commits}) == len(self.commits)
        assert self.events == [event for c in self.commits for event in c.events]
        assert len({event.event_id for event in self.events}) == len(self.events)

    def csv(self, name):
        with (self.path / name).open(encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))

    def ledger(self):
        """Rebuild balances from initial endowments and signed postings, not pack helpers."""
        params = self.config["scenario_params"]
        if self.config["scenario"] == "e1":
            params = params["market"]
        balances = defaultdict(int)
        aliases = self.config["scenario"] == "e1"
        for account in params["accounts"]:
            actor = account["account_id"]
            if aliases:
                actor = alias(self.config["episode_id"], actor)
            balances[actor, "cash", "available"] = account.get("settled_cash", 0)
            for symbol, quantity in account.get("positions", {}).items():
                balances[actor, "shares:" + symbol, "available"] = quantity
        for instrument in params["instruments"]:
            balances["__issuance", "shares:" + instrument["symbol"], "issued"] = -instrument["issued_shares"]
        ids = set()
        for line in (self.path / "account_journal.jsonl").read_text(encoding="utf-8").splitlines():
            entry = self.codec.loads(line)
            assert entry.transaction_id not in ids
            ids.add(entry.transaction_id)
            totals = defaultdict(int)
            for posting in entry.postings:
                totals[posting.asset] += posting.amount
                balances[posting.account_id, posting.asset, posting.bucket] += posting.amount
            assert all(value == 0 for value in totals.values())
            for (_, _, bucket), value in balances.items():
                assert value <= 0 if bucket in {"payable", "debt", "borrowed", "issued"} else value >= 0
        return balances


def alias(episode, role):
    return hashlib.sha256(f"{episode}:actor:{role}".encode()).hexdigest()[:20]


def economic(balances, actor, asset):
    return sum(value for (owner, item, _), value in balances.items() if owner == actor and item == asset)
