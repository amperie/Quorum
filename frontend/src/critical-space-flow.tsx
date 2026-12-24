import { useEffect, useState } from "react";
import { api, q, query } from "./runtime";
import { Status, useResource } from "./components";
import type { RecordData, Run } from "./types";
import { decisionAxis } from "./decision-axis";
import { communicationScope, updateCommunicationScope } from "./communication-scope";
import { CommunicationCard } from "./communication-card";

export function CriticalSpaceFlow({run,view,space,participant}: {run:Run;view:RecordData;space?:string;participant?:string}) {
  const axis=decisionAxis(run.decision_axis,run.horizon);
  const saved=communicationScope(q.state.page,run.id);
  const [flow,setFlow]=useState(saved.flow||"agents"),[cursor,setCursor]=useState<string|null>(null);
  const [round,setRound]=useState<string>(saved.round||"");
  const [automatic,setAutomatic]=useState(!saved.flow),[notice,setNotice]=useState(false);
  const chooseFlow=(value:string)=>{setAutomatic(false);setNotice(false);setFlow(value);setCursor(null);q.savePage(updateCommunicationScope(q.state.page,run.id,{flow:value,record:null}));};
  const chooseRound=(value:string)=>{setRound(value);setCursor(null);q.savePage(updateCommunicationScope(q.state.page,run.id,{round:value,record:null}));};
  const waitingForAxis=Boolean(round&&!run.decision_axis);
  const activeRound=axis.enabled&&Number(round)>=1&&Number(round)<=axis.count?round:"";
  useEffect(()=>{setCursor(null);setNotice(false);},[space,participant]);
  const kind=flow==="delivery"?"delivery":"communication";
  const start=activeRound?String(axis.boundary(activeRound)):"0",end=activeRound?String(axis.boundary(activeRound,true)):null;
  const result=useResource(signal=>waitingForAxis?Promise.resolve(null):api<RecordData[]>(`/runs/${run.id}/critical-analysis?${query({view,kind,flow:flow==="delivery"?"all":flow,space_id:space,actor_id:participant,limit:25,cursor,start_us:start,end_us:end})}`,{signal}),[run.id,view,flow,space,participant,cursor,start,end,waitingForAxis]);
  useEffect(()=>{if(automatic&&flow==="agents"&&result.data){setAutomatic(false);if(!result.data.data.length&&!result.data.page?.next_cursor){setNotice(true);setFlow("updates");q.savePage(updateCommunicationScope(q.state.page,run.id,{flow:"updates"}));}}},[automatic,flow,result.data]);
  return <section className="space-flow"><h3>Recorded messages &amp; activity</h3>
    <p>Read agent publications first. System feeds and delivery records are separate; a published message is not proof of receipt.</p>
    {notice&&<p role="status">No agent-authored publications were recorded for this selection. Showing system updates instead.</p>}
    <div className="activity-controls"><label>Activity type<select aria-label="Activity type (Communication record type)" value={flow} onChange={e=>chooseFlow(e.target.value)}>
      <option value="agents">Agent messages &amp; publications</option><option value="updates">System feeds &amp; updates</option><option value="delivery">Recipient deliveries</option><option value="all">All publications &amp; routing</option>
    </select></label>
    {axis.enabled&&<label>Round{axis.count<=200?<select aria-label="Activity round" value={activeRound} onChange={e=>chooseRound(e.target.value)}><option value="">All rounds</option>{Array.from({length:axis.count},(_,i)=><option key={i} value={String(i+1)}>{i+1}</option>)}</select>:<input aria-label="Activity round" type="number" min={1} max={axis.count} placeholder="All rounds" value={activeRound} onChange={e=>chooseRound(e.target.value)}/>}</label>}</div>
    {flow==="updates"&&(space||participant)&&<p>System updates include upstream sources on configured routes to this selection. These paths do not confirm delivery.</p>}
    {waitingForAxis&&<p role="status">Restoring the recorded round selection…</p>}
    <Status {...result}>{result.data&&<>
      <p className="muted">{result.data.data.length} records on this page{space?` · space ${space}`:" · all spaces"}{participant?` · ${kind==="delivery"?"recipient":flow==="updates"?"feeds connected to":"author"} ${participant}`:""}. These are activity records, not configured access connections.</p>
      {!result.data.data.length&&<p>{flow==="agents"?"No agent-authored publications were recorded for this selection. Choose System feeds & updates to inspect observations supplied to agents.":"No recorded activity matches this selection."}</p>}
      {result.data.data.map(row=><CommunicationCard key={row.id} row={row} run={run} view={view} time={axis.label(row.time_us,q.seconds)}/>)}
      <button disabled={!cursor} onClick={()=>setCursor(null)}>First messages</button>{" "}
      <button disabled={!result.data.page?.next_cursor} onClick={()=>setCursor(result.data!.page!.next_cursor!)}>Next messages</button>
    </>}</Status>
  </section>;
}
