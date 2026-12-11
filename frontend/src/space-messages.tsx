import { useEffect, useRef, useState } from "react";
import { Status, useResource } from "./components";
import { api, query } from "./runtime";
import type { RecordData, Run } from "./types";
import { decisionAxis } from "./decision-axis";
import { formatSimTime } from "./format";
import { renderInteraction } from "./event-detail";
import { SpaceDescription } from './space-description-card';

const stages: Record<string,{label:string;description:string}>= {
  published:{label:"Published",description:"A message was added to a space."},
  routed:{label:"Routed",description:"A message moved between spaces, with any changes recorded."},
  delivered:{label:"Delivered",description:"The message reached the listed recipients."},
  issue:{label:"Held / skipped",description:"Delivery was paused or did not complete."},
};

function InteractionContent({data,event,view}:{data:RecordData;event:RecordData;view:RecordData}) {
  const root=useRef<HTMLDivElement>(null);
  useEffect(()=>{const controller=new AbortController();root.current!.replaceChildren(renderInteraction(data,event,{loadDecision:async (previous:RecordData)=>(await api(`/runs/${event.source_run_id}/interactions/${previous.id}?${query({view})}`,{signal:controller.signal})).data}));return()=>controller.abort();},[data,event,view]);
  return <div ref={root}/>;
}

function MessageDetail({event,view,onClose,onEvent}: {event:RecordData;view:RecordData;onClose:()=>void;onEvent:(value:RecordData|null)=>void}) {
  const heading=useRef<HTMLHeadingElement>(null);
  useEffect(()=>{heading.current?.focus({preventScroll:true});heading.current?.scrollIntoView({block:"nearest"});},[]);
  const result=useResource(async signal=>(await api(`/runs/${event.source_run_id}/interactions/${event.id}?${query({view})}`,{signal})).data,[event.id,event.source_run_id,view]);
  const data=result.data;
  useEffect(()=>{onEvent({event,detail:data});},[event,data,onEvent]);
  useEffect(()=>()=>onEvent(null),[onEvent]);
  return <section className="space-message-detail" onKeyDown={e=>{if(e.key==='Escape')onClose();}}><h4 ref={heading} tabIndex={-1}>Event details</h4><button onClick={onClose}>Close message details</button><Status {...result}>
    {data&&<InteractionContent data={data} event={event} view={view}/>}
  </Status></section>;
}

function MessagePage({run,view,range,space,participant,stage,onEvent}: {run:Run;view:RecordData;range:RecordData;space:string;participant:string;stage:string;onEvent:(value:RecordData|null)=>void}) {
  const [cursor,setCursor]=useState<string|null>(null),[selected,setSelected]=useState<RecordData|null>(null);
  const trigger=useRef<HTMLButtonElement|null>(null);
  const open=(event:RecordData,button:HTMLButtonElement)=>{trigger.current=button;setSelected(event);};
  const result=useResource(async signal=>await api<RecordData[]>(`/runs/${run.id}/activity?${query({view,start_us:range.start_us,end_us:range.end_us,
    filters:{information_stage:stage,space,participant,routine:"true"},limit:25,cursor})}`,{signal}),[run.id,view,range.start_us,range.end_us,space,participant,stage,cursor]);
  const response=result.data,rows=response?.data||[];
  return <div className="round-messages"><Status {...result}>{response&&<>
    <p>{(response.page as RecordData)?.total_matches} recorded information events · {range.label}{space?` · ${space}`:" · all spaces"}{participant?` · involving ${participant}`:""}. Up to 25 events per page.</p>
    {!rows.length&&<p>No recorded information flow matches this selection.</p>}
    <ol>{rows.map(event=><li key={`${event.source_run_id}:${event.id}`} className="message-event" data-event-type={event.type}><button className={`message-dot ${event.information_stage}`} aria-label={`Open ${stages[event.information_stage]?.label} event in ${event.presentation?.space}`} title={`${stages[event.information_stage]?.label}: ${event.presentation?.title}`} aria-pressed={selected?.id===event.id} onClick={e=>open(event,e.currentTarget)}/><button className="message-summary" onClick={e=>open(event,e.currentTarget)} aria-pressed={selected?.id===event.id}>
      <span className={`message-stage ${event.information_stage}`}>{stages[event.information_stage]?.label||"Information"}</span>{" "}
      <strong>{event.presentation?.space}</strong> · {decisionAxis(run.decision_axis,run.horizon).label(event.sim_time_us,formatSimTime)}<br/>
      {event.presentation?.fields?.['What happened']||event.presentation?.title||'Recorded message'}
      {event.presentation?.fields?.Transfer&&<small><strong>{event.presentation.fields.Transfer}</strong> · {event.presentation.fields.Transformation}</small>}
      {event.information_stage==='delivered'&&<small>Received by: {event.presentation?.participants?.join(', ')||'Not recorded'}</small>}
    </button><details><summary>Space descriptions &amp; advertised capabilities</summary>{(event.presentation?.space_details||[]).map((s:RecordData)=><SpaceDescription key={s.space_id} space={s}/>)}</details></li>)}</ol>
    <button disabled={!cursor} onClick={()=>{setCursor(null);setSelected(null);}}>First messages</button>{" "}<button disabled={!response.page?.next_cursor} onClick={()=>{setCursor(response.page?.next_cursor||null);setSelected(null);}}>Next messages</button>
  </>}</Status>{selected&&<MessageDetail key={`${selected.source_run_id}:${selected.id}`} event={selected} view={view} onEvent={onEvent} onClose={()=>{setSelected(null);trigger.current?.focus();}}/>}</div>;
}

export function SpaceMessages({run,view,axis,space="",participant="",onEvent}: {run:Run;view:RecordData;axis:RecordData|null;space?:string;participant?:string;onEvent:(value:RecordData|null)=>void}) {
  const [index,setIndex]=useState(-1),[stage,setStage]=useState("all");
  const groups:RecordData[]=axis?.groups?.length?axis.groups:(axis?.steps||[]).map((t:string,i:number)=>({label:`Round ${i+1}`,start_us:t,end_us:i+1<axis!.steps.length?String(BigInt(axis!.steps[i+1])-1n):run.horizon}));
  const ranges=groups.length&&BigInt(groups[0].start_us)>0n?[{label:"Setup",start_us:"0",end_us:String(BigInt(groups[0].start_us)-1n)},...groups]:groups;
  const range=ranges[index]||{label:"Full run",start_us:"0",end_us:run.horizon};
  return <section className="space-flow"><h3>Information flow by {axis?.groups?.length?'task round':'decision round'}</h3>
    <p>Choose a round, then select an event to read the message and follow its path.</p>
    <details className="message-legend"><summary>What do these event types mean?</summary>{Object.entries(stages).map(([key,value])=><p key={key}><span className={`message-stage ${key}`}>{value.label}</span> {value.description}</p>)}<p>One message can have several events: publication, movement between spaces, and delivery.</p></details>
    <label>Information stage <select aria-label="Information stage" value={stage} onChange={e=>setStage(e.target.value)}><option value="all">All stages</option>{Object.entries(stages).map(([key,value])=><option key={key} value={key}>{value.label}</option>)}</select></label>
    <div className="space-flow-layout"><nav aria-label="Information flow rounds">
      <button aria-pressed={index===-1} onClick={()=>setIndex(-1)}>Full run</button>
      {ranges.slice(0,100).map((r,i)=><button key={i} aria-pressed={index===i} onClick={()=>setIndex(i)}>{r.label}</button>)}
      {ranges.length>100&&<label>Choose any decision round<select value={index} onChange={e=>setIndex(Number(e.target.value))}><option value={-1}>Full run</option>{ranges.map((r,i)=><option key={i} value={i}>{r.label}</option>)}</select></label>}
    </nav><MessagePage key={`${index}:${stage}:${space}:${participant}`} run={{...run,decision_axis:axis}} view={view} range={range} space={space} participant={participant} stage={stage} onEvent={onEvent}/></div>
  </section>;
}
