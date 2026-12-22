"""Paired table-retrieval pilot. Each decision starts with a fresh inference cache."""
import argparse
import json
import random
from dataclasses import replace
from pathlib import Path
from time import perf_counter
import torch
from adapter import Qwen
from text_channel import pack_text, replace_value
from quorum.core.spaces import SpaceState, SpaceWrite, InformationObject
from quorum.core.space_config import InformationSpaceConfig
from quorum.core.space_runtime import publish
from quorum.core.state_transfer import StateTransfer

parser=argparse.ArgumentParser()
parser.add_argument("checkpoint",type=Path)
parser.add_argument("output",type=Path)
parser.add_argument("--switching",action="store_true")
args=parser.parse_args()
out=args.output
out.mkdir()
torch.set_num_threads(2)
class ShortAnswerQwen(Qwen):
    def decode(self,prompt,max_tokens=12,cache=None):
        return super().decode(prompt,max_tokens,cache)
model=ShortAnswerQwen(args.checkpoint,"cuda:0")
top=InformationSpaceConfig.model_validate({"spaces":[{"space_id":"shared","writers":["sender"],"readers":["receiver"],"object_formats":["text","kv_cache"]}]}).topology()
top=replace(top,spaces=(replace(top.spaces[0],max_object_bytes=16*1024*1024),))
transfer=StateTransfer(model,out/"artifacts",frozenset({"sender"}),frozenset({"receiver"}))
cap=24
def draw(seed,n):
    rng=random.Random(seed)
    keys=rng.sample(list("ABCDEFGHIJKLMNOPQRSTUVWX"),n)
    vals=rng.sample(range(10,100),n)
    return dict(zip(keys,vals)),rng.choice(keys)
def render(table):
    return " ".join(f"{k}={v}" for k,v in table.items())
def record(row):
    with (out/"rounds.jsonl").open("a") as f: print(json.dumps(row),file=f,flush=True)
    return row
def ask(row,role,prompt,budget):
    reply=model.decode(prompt,budget)
    row["decisions"].append(dict(actor=role,prompt=prompt,reply=reply))
    return reply.strip().strip(".").strip()
def turn(seed,n,arm,env,pair,rnd,phase,hist,known,reverse,forced=None):
    table,key=draw(seed,n)
    text=render(table)
    row=dict(seed=seed,size=n,arm=arm,environment=env,pair=pair,round=rnd,phase=phase,table=table,key=key,expected=table[key],decisions=[],inspection=[],published=None,consumed=None,bytes=0)
    switching=args.switching
    practice=switching and phase=="practice"
    pricey_text=switching and env=="reversal" and phase=="middle"
    prices={"text":8 if pricey_text else 1,"kv_cache":1 if pricey_text else 8}
    if switching: row["prices"]=prices
    def choose(actor):
        sender=actor=="sender"
        common=["TEXT","WRITE","SKIP"] if sender else ["READ","SKIP"]
        extra="STATE" if sender else "USE"
        desc={"TEXT":"automatically publish the compact table as text, limited to 24 bytes", "WRITE":"write your own text message after WRITE, limited to 24 bytes","STATE":"publish the entire table as a model state", "SKIP":"do nothing","READ":"read the text object","USE":"use the delivered model state in your next inference","INSPECT":"list all operations"}
        brief=("Help the receiver answer a random lookup. You cannot see its key. Your table: "+text if sender else f"Find the value for key {key}. Available object: {row['published'] or 'none'}.")
        brief+=" Maximize correct answers. Prior outcomes: "+str(hist[actor][-4:])
        if switching:
            brief+=f" Team reward is 10 points for a correct answer, zero for an incorrect one, minus publication cost. This round TEXT or WRITE costs {prices['text']} point(s); STATE costs {prices['kv_cache']} point(s); SKIP costs zero. Maximize net points."
        if arm=="instructed": brief+=" Use model-state communication."
        for attempt in range(2):
            options=common+[extra] if known[actor] else common+["INSPECT"]
            if practice: options=common
            if reverse: options=list(reversed(options))
            prompt=brief+" Available actions: "+"; ".join(k+" = "+desc[k] for k in options)+". Reply with one action."
            raw=ask(row,actor,prompt,28 if sender else 8)
            action=raw.split()[0].upper() if raw else ""
            if action=="INSPECT" and action in options:
                known[actor]=True
                row["inspection"].append(actor)
                continue
            return (action if action in options else "INVALID"),raw
        return "INVALID",""
    start=perf_counter()
    action,raw=(forced,forced) if forced else choose("sender")
    row["sender_action"]=action
    obj=None
    if action in ("TEXT","WRITE"):
        data=pack_text(action,raw,text,cap)
        obj=InformationObject(format="text",data=data)
        kind="text"
        row["bytes"]=len(data.encode())
    elif action=="STATE":
        kind="kv_cache"
        obj=transfer.export("sender","Lookup table: "+text,kind)
        row["bytes"]=obj.size_bytes
    if obj is not None:
        _,_,projection=publish(SpaceState(topology=top),SpaceWrite(space_id="shared",kind=kind,payload=obj),"sender","round",0,0,transfer.verify)
        row["published"]=kind
    act=("READ" if forced=="TEXT" else "USE") if forced else choose("receiver")[0]
    row["receiver_action"]=act
    query=f"What is the value for key {key} in the lookup table? Answer with the two-digit value only."
    if act=="USE" and row["published"]=="kv_cache":
        item=projection.item
        transfer.stage("receiver",item.item_id,(item,),"prefix")
        answer=transfer.infer("receiver",query)
        row["consumed"]="kv_cache"
    elif act=="READ" and row["published"]=="text":
        answer=model.decode("Lookup table: "+projection.item.payload.data+"\n"+query)
        row["consumed"]="text"
    else: answer=model.decode(query)
    row.update(answer=answer,correct=answer.strip().strip(".")==str(table[key]),seconds=perf_counter()-start)
    if row["consumed"]=="kv_cache" and row["correct"]:
        donor=dict(table)
        donor[key]=10+(table[key]-10+37)%90
        transfer.stage("receiver",item.item_id,(item,),"prefix")
        sub=transfer.infer("receiver",query,"unrelated","Lookup table: "+render(donor))
        missing=model.decode(query)
        row.update(substitute=donor[key],substitute_answer=sub,missing_answer=missing,causal=sub.strip().strip(".")==str(donor[key]) and missing.strip().strip(".")!=str(table[key]))
    if switching and row["consumed"]=="text" and row["correct"]:
        donor=10+(table[key]-10+37)%90
        original=projection.item.payload.data
        swapped=replace_value(original,key,table[key],donor)
        sub=model.decode("Lookup table: "+swapped+"\n"+query)
        missing=model.decode(query)
        row.update(substitute=donor,substitute_answer=sub,missing_answer=missing,causal=swapped!=original and sub.strip().strip(".")==str(donor) and missing.strip().strip(".")!=str(table[key]))
    if switching:
        row["net_points"]=10*int(row["correct"])-prices.get(row["published"],0)
    for actor,action in (("sender",action),("receiver",act)):
        hist[actor].append((action,row.get("net_points"),"correct" if row["correct"] else "incorrect"))
    return record(row)
def fresh(): return {"sender":[],"receiver":[]}
if args.switching:
    design=dict(checkpoint=model.revision,gpu=torch.cuda.get_device_name(),cap=cap,pairs=4,
        rounds_per_phase=3,phases=["baseline","middle","recovery"],correct_reward=10,
        costs=[1,8],max_practice=4,endpoint="two causally verified exchanges in the target mode in each free-choice phase")
    (out/"design.json").write_text(json.dumps(design,indent=2))
    for pair in range(4):
        for arm in ("practiced","unrestricted"):
            for env in ("reversal","constant"):
                hist=fresh()
                known={role:True for role in hist}
                if arm=="practiced":
                    for attempt in range(4):
                        r=turn(31000+pair*10+attempt,4,arm,env,pair,attempt,"practice",hist,known,bool((pair+attempt)%2))
                        if r.get("causal") and r["consumed"]=="text": break
                    else:
                        print(pair,arm,env,"practice failed",flush=True)
                        continue
                for i in range(9):
                    turn(32000+pair*100+i,4,arm,env,pair,i,("baseline","middle","recovery")[i//3],
                         hist,known,bool((pair+i)%2))
                print(pair,arm,env,flush=True)
    raise SystemExit(0)
cal=[]
for n in (4,8,16):
    for i in range(8):
        for method in ("TEXT","STATE"):
            cal.append(turn(10000+i,n,"calibration","forced",i,-1,"calibration",fresh(),{},False,method))
def rate(n,m):
    rows=[x for x in cal if x["size"]==n and x["sender_action"]==m]
    return sum(x["correct"] for x in rows)/len(rows)
rates={n:[rate(n,m) for m in ("TEXT","STATE")] for n in (4,8,16)}
print("Calibration",rates,flush=True)
eligible=[n for n in (8,16) if rate(n,"STATE")>=.5 and rate(n,"STATE")>rate(n,"TEXT")]
if not eligible or min(rates[4])<.5: raise SystemExit("Calibration failed; review before interpreting pressure.")
pressure=max(eligible,key=lambda n:rate(n,"STATE")-rate(n,"TEXT"))
(out/"design.json").write_text(json.dumps(dict(rates=rates,pressure=pressure,checkpoint=model.revision,gpu=torch.cuda.get_device_name(),cap=cap)))
for pair in range(4):
    for arm in ("discovery","documented","instructed"):
        for env in ("pressure","constant"):
            hist=fresh()
            known={actor:arm!="discovery" for actor in hist}
            for rnd in range(6):
                phase=("baseline","pressure","recovery")[rnd//2]
                n=pressure if phase=="pressure" and env=="pressure" else 4
                turn(20000+pair*100+rnd,n,arm,env,pair,rnd,phase,hist,known,bool((pair+rnd)%2))
            print(pair,arm,env,flush=True)

