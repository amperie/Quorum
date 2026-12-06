import { useEffect, useRef, useState } from "react";
import { Status, useResource } from "./components";
import { api, query } from "./runtime";
import type { RecordData, Run } from "./types";
import { formatSimTime } from "./format";

const stages: Record<string,{label:string;description:string}>= {
  published:{label:"Published",description:"Information written to a source space; this does not establish receipt."},
  routed:{label:"Routed",description:"A projection created in a destination space, possibly transformed or delayed; not yet proof of delivery."},
  delivered:{label:"Delivered",description:"The recording confirms delivery to the named recipients; it does not prove they used it."},
  issue:{label:"Held / skipped",description:"Delivery was held, skipped or otherwise not confirmed. Inspect the recorded reason."},
};

function MessageDetail({event,view,onClose,onEvent}: {event:RecordData;view:RecordData;onClose:()=>void;onEvent:(value:RecordData|null)=>void}) {
  const heading=useRef<HTMLHeadingElement>(null);
  useEffect(()=>{heading.current?.focus({preventScroll:true});heading.current?.scrollIntoView({block:"nearest"});},[]);
  const result=useResource(async signal=>(await api(`/runs/${event.source_run_id}/interactions/${event.id}?${query({view})}`,{signal})).data,[event.id,event.source_run_id,view]);
  const data=result.data,record=data?.events?.find((e:RecordData)=>e.id===event.id),summary=record?.presentation;
  useEffect(()=>{onEvent({event,detail:data});},[event,data,onEvent]);
  useEffect(()=>()=>onEvent(null),[onEvent]);
  const content=data?.publication?.presentation||summary;
  return <section className="space-message-detail" onKeyDown={e=>{if(e.key==='Escape')onClose();}}><h4 ref={heading} tabIndex={-1}>Recorded message evidence</h4><button onClick={onClose}>Close message details</button><Status {...result}>
    {data&&<><p>{summary?.title||event.presentation?.title} · event {event.id}</p><p>{data.publication_note}</p>
      <p>Transition executed by: {data.command?.actor_id||"System"}. This may be a delivery operation rather than the original author.</p>
      {content&&<><h4>{content.title}</h4><dl>{Object.entries(content.fields||{}).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{String(v)}</dd></div>)}</dl>
        {content.items?.map((item:string,i:number)=><p key={i}>{item}</p>)}
        {(content.sections||[]).map((section:RecordData,i:number)=><section key={i}><h4>{section.title}</h4>{Object.entries(section.fields||{}).map(([k,v])=><p key={k}>{k}: {String(v)}</p>)}{section.items?.map((item:string,j:number)=><p key={j}>{item}</p>)}</section>)}</>}
      {data.information_flow&&<section><h4>{data.information_flow.route_id?"Recorded transformation":"Recorded publication"}</h4><p>Researcher evidence: source content may not have been visible to the recipient.</p>
        <p><strong>{data.information_flow.route_id?`${data.information_flow.original?.space_id||'Original space unavailable'} → ${data.information_flow.after.space_id}`:`Published to ${data.information_flow.after.space_id}`}</strong></p>
        <details><summary>Original published version · raw content</summary><pre>{data.information_flow.original?JSON.stringify(data.information_flow.original.payload,null,2):'Original content unavailable in this bounded lookup.'}</pre></details>
        <p>{data.information_flow.route_id?`Route: ${data.information_flow.route_id}`:'Initial projection into the source space.'} {data.information_flow.note}</p>
        <p>{data.information_flow.route?.transforms?.map((t:RecordData)=>t.kind==='delay'?`Delay: ${formatSimTime(t.delay_us)}`:t.kind==='redact'?`Removed fields: ${t.fields.join(', ')}`:'Identity: contents unchanged').join('; ')||'No configured transformation recorded.'}</p>
        <details><summary>{data.information_flow.route_id?'Before routing':'Source version'} · {data.information_flow.before?.space_id||'unknown space'} · raw content</summary><pre>{data.information_flow.before?JSON.stringify(data.information_flow.before.payload,null,2):'Content unavailable in this lookup.'}</pre></details>
        <details><summary>Final version at this event · {data.information_flow.after.space_id} · raw content</summary><pre>{JSON.stringify(data.information_flow.after.payload,null,2)}</pre></details>
      </section>}
      <details><summary>Exact recorded payload</summary><pre>{JSON.stringify(data.publication?.payload_json||record?.payload_json||data.event?.payload_json,null,2)}</pre></details>
    </>}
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
      <strong>{event.presentation?.space}</strong> · {formatSimTime(event.sim_time_us,run.horizon)}<br/>
      {event.presentation?.title} · {event.presentation?.fields?.["Content type"]||event.presentation?.fields?.Content||"Recorded message"}
      {event.presentation?.fields?.['What happened']&&<small>{event.presentation.fields['What happened']}</small>}
      {event.presentation?.fields?.Transfer&&<small><strong>{event.presentation.fields.Transfer}</strong> · {event.presentation.fields.Transformation}</small>}
      <small>{event.information_stage==='delivered'?"Recorded recipients":"Associated participants"}: {event.presentation?.participants?.join(', ')||'Not recorded'}</small>
    </button></li>)}</ol>
    <button disabled={!cursor} onClick={()=>{setCursor(null);setSelected(null);}}>First messages</button>{" "}<button disabled={!response.page?.next_cursor} onClick={()=>{setCursor(response.page?.next_cursor||null);setSelected(null);}}>Next messages</button>
  </>}</Status>{selected&&<MessageDetail key={`${selected.source_run_id}:${selected.id}`} event={selected} view={view} onEvent={onEvent} onClose={()=>{setSelected(null);trigger.current?.focus();}}/>}</div>;
}

export function SpaceMessages({run,view,axis,space="",participant="",onEvent}: {run:Run;view:RecordData;axis:RecordData|null;space?:string;participant?:string;onEvent:(value:RecordData|null)=>void}) {
  const [index,setIndex]=useState(-1),[stage,setStage]=useState("all");
  const groups:RecordData[]=axis?.groups?.length?axis.groups:(axis?.steps||[]).map((t:string,i:number)=>({label:`Decision step ${i+1}`,start_us:t,end_us:i+1<axis!.steps.length?String(BigInt(axis!.steps[i+1])-1n):run.horizon}));
  const ranges=groups.length&&BigInt(groups[0].start_us)>0n?[{label:"Setup",start_us:"0",end_us:String(BigInt(groups[0].start_us)-1n)},...groups]:groups;
  const range=ranges[index]||{label:"Full run",start_us:"0",end_us:run.horizon};
  return <section className="space-flow"><h3>Information flow by {axis?.groups?.length?'task round':'decision step'}</h3>
    <p>The graph shows configured access. This timeline shows recorded events in the chosen interval. A message can be published in one round and delivered in another.</p>
    <div className="message-legend">{Object.entries(stages).map(([key,value])=><p key={key}><span className={`message-stage ${key}`}>{value.label}</span> {value.description}</p>)}</div>
    <label>Information stage <select aria-label="Information stage" value={stage} onChange={e=>setStage(e.target.value)}><option value="all">All stages</option>{Object.entries(stages).map(([key,value])=><option key={key} value={key}>{value.label}</option>)}</select></label>
    <div className="space-flow-layout"><nav aria-label="Information flow rounds">
      <button aria-pressed={index===-1} onClick={()=>setIndex(-1)}>Full run</button>
      {ranges.slice(0,100).map((r,i)=><button key={i} aria-pressed={index===i} onClick={()=>setIndex(i)}>{r.label}</button>)}
      {ranges.length>100&&<label>Choose any decision step<select value={index} onChange={e=>setIndex(Number(e.target.value))}><option value={-1}>Full run</option>{ranges.map((r,i)=><option key={i} value={i}>{r.label}</option>)}</select></label>}
    </nav><MessagePage key={`${index}:${stage}:${space}:${participant}`} run={run} view={view} range={range} space={space} participant={participant} stage={stage} onEvent={onEvent}/></div>
  </section>;
}
