import { useEffect, useRef, useState } from "react";
import { api, q, query } from "./runtime";
import { SpaceDescription } from "./space-description-card";
import type { RecordData, Run } from "./types";
import "./unified-timeline.css";
import { decisionAxis } from "./decision-axis";

const titleOf=(row:RecordData)=>row.kind==="model_call"?`Model call · ${row.actor_id} · ${row.payload.status} · ${row.payload.purpose}`:row.payload.presentation?.title||row.payload.type||"Recorded event";

export function ModelCallDetails({content}: {content:RecordData}) {
  const request=content.fields?.request?.fields, result=content.fields?.result?.fields;
  if(!request)return null;
  return <section className="model-call-readable">
    <p>{request.provider} · {request.model} · {result?.status}</p>
    <h4>Framework system prompt</h4><pre>{request.system_prompt||"No system prompt recorded."}</pre>
    <h4>Agent prompt</h4><pre>{request.prompt}</pre>
    {!!request.history?.length&&<details><summary>Conversation history ({request.history.length} messages)</summary>
      {request.history.map((message:RecordData,index:number)=><section key={index}><h4>{message.fields?.role||message.role}</h4><pre>{message.fields?.content||message.content}</pre></section>)}
    </details>}
    <h4>Recorded response</h4><pre>{result?.raw_text||JSON.stringify(result?.output?.fields||result?.output,null,2)||"No response recorded."}</pre>
  </section>;
}

export function CriticalTimeline({rows,run,view}: {rows:RecordData[];run:Run;view:RecordData}) {
  const axis=decisionAxis(run.decision_axis,run.horizon);
  const [selected,setSelected]=useState<RecordData|null>(null),[content,setContent]=useState<RecordData|null>(null);
  const [error,setError]=useState(""),[loading,setLoading]=useState(false);
  const evidence=useRef<HTMLDivElement>(null),heading=useRef<HTMLHeadingElement>(null),trigger=useRef<HTMLButtonElement|null>(null);
  const savedScroll=useRef(0);
  useEffect(()=>{
    if(!selected)return;
    const controller=new AbortController();
    setContent(null);setError("");setLoading(Boolean(selected.payload.content_key));
    heading.current?.focus({preventScroll:true});
    if(window.innerWidth<900)heading.current?.scrollIntoView({block:"start"});
    if(selected.payload.content_key)void api(`/runs/${run.id}/critical-content/${selected.payload.content_key}?${query({view})}`,{signal:controller.signal})
      .then(result=>{if(!controller.signal.aborted)setContent(result.data);})
      .catch((e:Error)=>{if(!controller.signal.aborted)setError(e.message);})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[selected,run.id,view]);
  useEffect(()=>{evidence.current?.replaceChildren(...(selected?[q.evidenceDetails("Complete recorded data",{metadata:selected.payload,content})]:[]));},[selected,content]);
  const choose=(row:RecordData,button:HTMLButtonElement)=>{savedScroll.current=window.scrollY;trigger.current=button;if(selected?.id!==row.id)setContent(null);setSelected(row);};
  const close=()=>{setSelected(null);trigger.current?.focus({preventScroll:true});window.scrollTo({top:savedScroll.current});};
  const presentation=selected?.payload.presentation;
  return <div className="activity-layout critical-timeline">
    <ol className="activity-feed unified-timeline" aria-label="Recorded event timeline">
      {rows.map(row=>{const p=row.payload.presentation;const title=titleOf(row);
        return <li key={row.id} className={`activity-card${selected?.id===row.id?" timeline-active":""}`}>
          <button className="timeline-event-marker" aria-label={`Open event: ${title}`} aria-pressed={selected?.id===row.id} onClick={e=>choose(row,e.currentTarget)}/>
          <button aria-pressed={selected?.id===row.id} onClick={e=>choose(row,e.currentTarget)}>
            <time>{axis.label(row.time_us,q.seconds)}</time><strong>{title}</strong>
          </button>
          <div className="activity-preview"><span className="activity-category">{row.kind==="model_call"?"Model call":p?.category||"Event"}</span>
            {(p?.participants?.length?p.participants:[row.actor_id]).filter(Boolean).join(" · ")}
          </div>
        </li>;
      })}
    </ol>
    <aside className="activity-panel" aria-label="Interaction detail" hidden={!selected} onKeyDown={e=>{if(e.key==="Escape")close();}}>
      {selected&&<><button onClick={close}>Close detail</button>
        <h3 ref={heading} tabIndex={-1}>{titleOf(selected)}</h3>
        <p>{axis.label(selected.time_us,q.seconds)}</p>
        <dl className="event-facts">{Object.entries(presentation?.fields||{}).map(([label,value])=><div key={label}><dt>{label}</dt><dd>{String(value)}</dd></div>)}</dl>
        {(presentation?.space_details||[]).map((space:RecordData)=><SpaceDescription key={space.space_id} space={space}/>)}
        {loading&&<p role="status">Loading recorded details…</p>}{error&&<p role="alert">{error}</p>}
        {selected.kind==="model_call"&&content&&<ModelCallDetails content={content}/>}
        {selected.payload.observation_snapshots==="archived"&&<p>Full observation snapshots are archived. Select a model-call event to inspect the recorded model inputs.</p>}
        <div ref={evidence}/>
      </>}
    </aside>
  </div>;
}
