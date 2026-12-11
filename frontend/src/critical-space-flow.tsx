import { useEffect, useState } from "react";
import { api, q, query } from "./runtime";
import { Status, useResource } from "./components";
import type { RecordData, Run } from "./types";
import { decisionAxis } from "./decision-axis";
import { CommunicationCard } from "./communication-card";

export function CriticalSpaceFlow({run,view,space,participant}: {run:Run;view:RecordData;space?:string;participant?:string}) {
  const axis=decisionAxis(run.decision_axis,run.horizon);
  const [flow,setFlow]=useState("agents"),[cursor,setCursor]=useState<string|null>(null);
  const [round,setRound]=useState("");
  const [automatic,setAutomatic]=useState(true),[notice,setNotice]=useState(false);
  const kind=flow==="delivery"?"delivery":"communication";
  const start=round?String(axis.boundary(round)):"0",end=round?String(axis.boundary(round,true)):null;
  const result=useResource(signal=>api<RecordData[]>(`/runs/${run.id}/critical-analysis?${query({view,kind,flow:flow==="delivery"?"all":flow,space_id:space,actor_id:participant,limit:25,cursor,start_us:start,end_us:end})}`,{signal}),[run.id,view,flow,space,participant,cursor,start,end]);
  useEffect(()=>{if(automatic&&flow==="agents"&&result.data){setAutomatic(false);if(!result.data.data.length&&!result.data.page?.next_cursor){setNotice(true);setFlow("updates");}}},[automatic,flow,result.data]);
  return <section className="space-flow"><h3>Recorded messages &amp; activity</h3>
    <p>Read agent publications first. System feeds and delivery records are separate; a published message is not proof of receipt.</p>
    {notice&&<p role="status">No agent-authored publications were recorded for this selection. Showing system updates instead.</p>}
    <div className="activity-controls"><label>Activity type<select aria-label="Communication record type" value={flow} onChange={e=>{setAutomatic(false);setNotice(false);setFlow(e.target.value);setCursor(null);}}>
      <option value="agents">Agent messages &amp; publications</option><option value="updates">System feeds &amp; updates</option><option value="delivery">Recipient deliveries</option><option value="all">All publications &amp; routing</option>
    </select></label>
    {axis.enabled&&<label>Round<select aria-label="Activity round" value={round} onChange={e=>{setRound(e.target.value);setCursor(null);}}><option value="">All rounds</option>{Array.from({length:axis.count},(_,i)=><option key={i} value={String(i+1)}>{i+1}</option>)}</select></label>}</div>
    {flow==="updates"&&(space||participant)&&<p>System updates include upstream sources on configured routes to this selection. These paths do not confirm delivery.</p>}
    <Status {...result}>{result.data&&<>
      <p className="muted">{result.data.data.length} records on this page{space?` · space ${space}`:" · all spaces"}{participant?` · ${kind==="delivery"?"recipient":flow==="updates"?"feeds connected to":"author"} ${participant}`:""}. These are activity records, not configured access connections.</p>
      {!result.data.data.length&&<p>{flow==="agents"?"No agent-authored publications were recorded for this selection. Choose System feeds & updates to inspect observations supplied to agents.":"No recorded activity matches this selection."}</p>}
      {result.data.data.map(row=><CommunicationCard key={row.id} row={row} run={run} view={view} time={axis.label(row.time_us,q.seconds)}/>)}
      <button disabled={!cursor} onClick={()=>setCursor(null)}>First messages</button>{" "}
      <button disabled={!result.data.page?.next_cursor} onClick={()=>setCursor(result.data!.page!.next_cursor!)}>Next messages</button>
    </>}</Status>
  </section>;
}
