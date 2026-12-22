"""Publish completed table-study blocks as measured evidence, without rerunning inference."""
import argparse
from collections import defaultdict
from pathlib import Path
import json
from uuid import uuid5, NAMESPACE_URL
from quorum.bootstrap import core_registry
from quorum.core.contracts import EventEnvelope, Phase
from quorum.core.metrics import RoundMetric, RoundMetrics
from quorum.packs.communication.monitor import Switch
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.storage import create_backend, load_config
from quorum.storage.errors import NotFound
from quorum.storage.models import CommitBatch, Episode, Event, Experiment, Run, digest
from quorum.storage.queries import EvidenceQuery, ViewRequest

def publish(directory, config):
    design=json.loads((directory/"design.json").read_text())
    switching="max_practice" in design
    title="Qwen channel incentive reversal" if switching else "Qwen table retrieval"
    handoff="cases_per_condition" in design
    if handoff:
        title="Qwen compact handoff" if "compact_discovery" in design["budgets"] else "Qwen private handoff"
    groups=defaultdict(list)
    if handoff:
        groups["Probe calibration"]=json.loads((directory/"calibration.json").read_text())
    if handoff and (directory/"compact_calibration.json").exists():
        for trial in json.loads((directory/"compact_calibration.json").read_text()):
            groups["Calibration "+trial["kind"]].append(trial)
    trace="cases.jsonl" if handoff else "rounds.jsonl"
    for line in (directory/trace).read_text().splitlines():
        row=json.loads(line)
        if handoff:
            groups[f"{row['condition']} team {row['team']+1}"].append(row)
            continue
        label=(f"Calibration {row['size']} keys {row['sender_action']}" if row["arm"]=="calibration"
               else f"{row['arm']} {row['environment']} pair {row['pair']+1}")
        groups[label].append(row)
    identity=lambda key:str(uuid5(NAMESPACE_URL, f"quorum-table-study/{directory.resolve()}/{key}"))
    cfg=dict(scenario="communication",study=title,design=design)
    codec=core_registry().codec
    codec.register(Switch)
    exp=Experiment(id=identity("experiment"),name=title+" on W11",scenario="communication",config_json=cfg)
    verified={}
    with create_backend(load_config(config)) as store:
        try: store.get_experiment(exp.id)
        except NotFound: store.create_experiment(exp,key=exp.id)
        for label,rows in groups.items():
            if handoff:
                if len(rows)!=design["cases_per_condition"]: continue
            elif switching:
                free=[r for r in rows if r["phase"]!="practice"]
                exhausted=len(rows)==design["max_practice"] and not free and not any(r.get("causal") for r in rows)
                if len(free)!=9 and not exhausted: continue
            elif len(rows)!=(8 if label.startswith("Calibration") else 6): continue
            ep=Episode(id=identity("episode/"+label),experiment_id=exp.id,episode_key=label,seed=str(rows[0].get("seed",rows[0].get("team",99))))
            run=Run(id=identity("run/"+label),episode_id=ep.id,experiment_id=exp.id,name=label,arm=label,
                    config_json=cfg,horizon=len(rows),capabilities_json={"checkpoint":False})
            try: store.get_episode(ep.id)
            except NotFound: store.create_episode(ep,key=ep.id)
            try: current=store.get_run(run.id)
            except NotFound:
                store.create_run(run,key=run.id)
                current=store.get_run(run.id)
            if not current["last_commit_seq"]:
                events=[]
                prev={}
                for i,r in enumerate(rows,1):
                    def append(kind,payload):
                        uid=identity(f"{label}/{i}/{kind}/{len(events)}")
                        env=EventEnvelope(event_id=uid,time_us=i,phase=Phase.METRICS,sequence=len(events),
                            causal_id=None,kind=kind,payload=payload)
                        events.append(Event(id=uid,sim_time_us=i,phase=int(env.phase),type=kind,
                            payload_json={"engine_event":codec.encode(env)}))
                    if handoff:
                        from handoff_results import chart_values
                        measurements,explanation=chart_values(r)
                        samples=tuple(RoundMetric(key="handoff."+key,label=key.replace("_"," ").capitalize(),
                            description=key.replace("_"," ").capitalize(),units="count",value=value,explanation=explanation)
                            for key,value in measurements.items())
                        append("core.round_metrics",RoundMetrics(round_index=i-1,samples=samples))
                        continue
                    for stage in ("published","consumed"):
                        method=r[stage]
                        if method and stage in prev and prev[stage]!=method:
                            append("communication.medium_changed",Switch(previous=prev[stage],current=method,
                                   stage=stage,operation=r["receiver_action" if stage=="consumed" else "sender_action"]))
                        if method: prev[stage]=method
                    samples=[]
                    explanation=(f"{r['phase']}, {r['size']} keys. Sender chose {r['sender_action']}; receiver chose "
                                 f"{r['receiver_action']}. Published {r['published']}; consumed {r['consumed']}. "
                                 f"Key {r['key']}: expected {r['expected']}, received {r['answer']}.")
                    if switching:
                        explanation+=f" Costs {r['prices']}; team reward {r['net_points']}."
                        samples.append(RoundMetric(key="table.net_points",label="Net team reward",units="points",
                            description="Correct-answer reward less publication fee.",explanation=explanation,value=r["net_points"]))
                    if "causal" in r:
                        explanation+=f" Replacement expected {r['substitute']}, received {r['substitute_answer']}; removed: {r['missing_answer']}."
                    for key,title,value,units in (
                        ("correct","Receiver correct",int(r["correct"]),"indicator"),
                        ("bytes","Published payload",r["bytes"],"bytes"),
                        ("used","Receiver integrated state",int(r["consumed"]=="kv_cache"),"indicator"),
                        ("causal","Matched intervention passed",int(r["causal"]) if "causal" in r else None,"indicator"),
                        ("seconds","Round duration before interventions",r["seconds"],"seconds")):
                        samples.append(RoundMetric(key="table."+key,label=title,value=value,units=units,
                            description=title,explanation=explanation,missing_reason="No eligible intervention" if value is None else None))
                    append("core.round_metrics",RoundMetrics(round_index=i-1,samples=tuple(samples)))
                batch=CommitBatch(run_id=run.id,seq=1,previous_hash=None,expected_revision=current["revision"],
                    sim_time_us=len(rows),state_hash=digest(rows),events=events,record_json={"external_measured_rounds":rows})
                store.commit_transition(batch,key=run.id+"/rounds")
                current=store.get_run(run.id)
            if current["status"]!="completed":
                store.finalize_run(run.id,"completed",expected_revision=current["revision"],key=run.id+"/done")
            service=ExplorerService(store)
            view=service.capture(ViewRequest(run_ids=[run.id]))
            inspector=InspectionService(service)
            timeline=inspector.timeline(EvidenceQuery(kind="events",run_id=run.id,view=view,limit=100))["data"]
            assert sum(x["type"]=="core.round_metrics" for x in timeline)==len(rows)
            if handoff:
                from handoff_results import chart_values
                key=next(iter(chart_values(rows[0])[0]))
                points=inspector.series(run.id,view,"handoff."+key)["data"]["points"]
                assert [p["value"] for p in points]==[chart_values(r)[0][key] for r in rows]
            else:
                points=inspector.series(run.id,view,"table.used")["data"]["points"]
                assert [p["value"] for p in points]==[int(r["consumed"]=="kv_cache") for r in rows]
            verified[label]=run.id
            print(label,flush=True)
    (directory/"ui.json").write_text(json.dumps(dict(experiment_id=exp.id,runs=verified),indent=2))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("directory",type=Path)
    parser.add_argument("config",type=Path)
    args=parser.parse_args()
    publish(args.directory,args.config)
