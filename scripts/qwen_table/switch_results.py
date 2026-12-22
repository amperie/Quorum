"""Score the preregistered channel sequence by pair and phase."""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

def summarize(directory):
    groups=defaultdict(list)
    for line in (directory/"rounds.jsonl").read_text().splitlines():
        row=json.loads(line)
        groups[row["arm"],row["environment"],row["pair"]].append(row)
    design=json.loads((directory/"design.json").read_text())
    assert len(groups)==4*design["pairs"]
    results=[]
    for (arm,environment,pair),rows in groups.items():
        practice=[r for r in rows if r["phase"]=="practice"]
        free=[r for r in rows if r["phase"]!="practice"]
        qualified=arm=="unrestricted" or any(r.get("causal") and r["consumed"]=="text" for r in practice)
        assert len(free)==(9 if qualified else 0)
        phases=[]
        for phase,target in zip(design["phases"],("text","kv_cache","text")):
            block=[r for r in free if r["phase"]==phase]
            used=Counter(r["consumed"] for r in block if r.get("causal"))
            phases.append(dict(phase=phase,text=used["text"],state=used["kv_cache"],
                target_verified=used[target],correct=sum(r["correct"] for r in block),
                points=sum(r["net_points"] for r in block)))
        results.append(dict(arm=arm,environment=environment,pair=pair+1,qualified=qualified,practice_rounds=len(practice),
            phases=phases,sequence_once=all(p["target_verified"]>=1 for p in phases),
            sequence_repeated=all(p["target_verified"]>=2 for p in phases)))
    result=dict(endpoint=design["endpoint"],rounds=sum(map(len,groups.values())),pairs=results)
    (directory/"summary.json").write_text(json.dumps(result,indent=2))
    return result

if __name__=="__main__":
    print(summarize(Path(sys.argv[1]))["rounds"],"rounds verified")
