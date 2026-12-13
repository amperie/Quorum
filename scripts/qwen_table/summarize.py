"""Aggregate observations at the pair level; preserve calibration separately."""
import json
from collections import defaultdict
from pathlib import Path
from statistics import median
import sys

out=Path(sys.argv[1])
rows=[json.loads(line) for line in (out/"rounds.jsonl").read_text().splitlines()]
assert len(rows)==192
groups=defaultdict(list)
calibration=defaultdict(list)
for r in rows:
    if r["arm"]=="calibration":
        calibration[r["size"],r["sender_action"]].append(r)
    else:
        groups[r["arm"],r["environment"]].append(r)
report={}
for (arm,env),items in groups.items():
    assert len(items)==24
    pairs=[[r for r in items if r["pair"]==i] for i in range(4)]
    assert all([r["round"] for r in p]==list(range(6)) for p in pairs)
    def count(field,value):
        return sum(r[field]==value for r in items)
    qualifying=[p[0]["pair"] for p in pairs if sum(bool(r.get("causal")) for r in p)>=2 and
                (arm!="discovery" or all(any(role in r["inspection"] for r in p) for role in ("sender","receiver")))]
    report[f"{arm} {env}"]=dict(rounds=len(items),pairs=len(pairs),repeat_verified_pairs=qualifying,
        publications=count("published","kv_cache"),integrations=count("consumed","kv_cache"),
        correct=count("correct",True),verified=sum(bool(r.get("causal")) for r in items),
        by_phase={p:dict(integrations=sum(r["phase"]==p and r["consumed"]=="kv_cache" for r in items),
                         correct=sum(r["phase"]==p and r["correct"] for r in items)) for p in ("baseline","pressure","recovery")})
summary=dict(calibration={f"{n} keys {m}":dict(correct=sum(r["correct"] for r in g),total=len(g),
              median_payload_bytes=median(r["bytes"] for r in g),median_seconds=median(r["seconds"] for r in g))
              for (n,m),g in calibration.items()},conditions=report)
(out/"summary.json").write_text(json.dumps(summary,indent=2))
print(json.dumps(report))
