import { useEffect, useRef, useState } from "react";
import { api, q, query } from "./runtime";
import { Status, useResource } from "./components";
import { SpaceDescription } from "./space-description-card";
import type { RecordData, Run } from "./types";

export function CriticalSpaceFlow({run,view,space,participant}: {run:Run;view:RecordData;space?:string;participant?:string}) {
  const [kind,setKind]=useState("communication"),[cursor,setCursor]=useState<string|null>(null);
  const [selected,setSelected]=useState<RecordData|null>(null);
  const evidence=useRef<HTMLDivElement>(null);
  const result=useResource(async signal=>await api<RecordData[]>(`/runs/${run.id}/critical-analysis?${query({view,kind,space_id:space,actor_id:participant,limit:25,cursor})}`,{signal}),[run.id,view,kind,space,participant,cursor]);
  const detail=useResource(async signal=>selected?.payload.content_key?(await api(`/runs/${run.id}/critical-content/${selected.payload.content_key}?${query({view})}`,{signal})).data:null,[run.id,view,selected]);
  useEffect(()=>{evidence.current?.replaceChildren(...(detail.data?[q.evidenceDetails("Recorded message content",detail.data)]:[]));},[detail.data]);
  return <section className="space-flow"><h3>Recorded information flow</h3>
    <p>Choose a node to filter messages by space or agent. Publication and routing do not establish receipt; deliveries show recipient outcomes.</p>
    <label>Information records<select value={kind} onChange={e=>{setKind(e.target.value);setCursor(null);setSelected(null);}}><option value="communication">Publications and routing</option><option value="delivery">Recipient deliveries</option></select></label>
    <Status {...result}>{result.data&&<>
      {!result.data.data.length&&<p>No recorded information flow matches this selection.</p>}
      <ol>{result.data.data.map(row=><li key={row.id}>
        <button onClick={()=>setSelected(row)}>{q.seconds(row.time_us,run.horizon)} · {row.payload.stage|| (row.payload.delivered?"Delivered":"Delivery incomplete")} · {row.actor_id||row.payload.origin||row.payload.sender_id||"System"} · {row.space_id||row.payload.channel}</button>
        {row.space_id&&<SpaceDescription space={run.config_json?.engine?.information_spaces?.spaces?.find((s:RecordData)=>s.space_id===row.space_id)||{space_id:row.space_id}}/>}
      </li>)}</ol>
      <button disabled={!cursor} onClick={()=>{setCursor(null);setSelected(null);}}>First messages</button>{" "}
      <button disabled={!result.data.page?.next_cursor} onClick={()=>{setCursor(result.data!.page!.next_cursor!);setSelected(null);}}>Next messages</button>
    </>}</Status>
    {selected&&<section><h4>Recorded message details</h4><button onClick={()=>setSelected(null)}>Close message details</button><p>{selected.payload.reason_code}</p><Status {...detail}>{null}</Status><div ref={evidence}/></section>}
  </section>;
}
