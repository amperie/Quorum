import { useRef, useState } from "react";
import { api, query } from "../runtime";
import { Status, useResource } from "../components";
import type { CompiledMetric, CompiledView } from "./compile";
import { formatOutcome } from "../format";
import type { Run, RecordData } from "../types";
import "./research-answer.css";

function MetricEvidence({run, readView, id}: {run: Run; readView: RecordData; id: string}) {
  const [retry,setRetry]=useState(0);
  const retryRegion=useRef<HTMLDivElement>(null);
  const result=useResource(async signal=>{
    const response=await api<RecordData[]>(`/runs/${encodeURIComponent(run.id)}/metrics?${query({view:readView,filters:{id},limit:2})}`,{signal});
    if(response.data.length!==1||response.data[0].id!==id) throw new Error("Recorded metric is unavailable at this read boundary.");
    const metric=response.data[0];
    return {metric,definitions:(await api<RecordData[]>(`/metric-definitions?${query({ids:[metric.definition_id]})}`,{signal})).data};
  },[run.id,readView,id,retry]);
  return <div ref={retryRegion} role="group" tabIndex={-1} aria-label="Recorded metric evidence">{result.error&&<button onClick={()=>{retryRegion.current?.focus();setRetry(v=>v+1);}}>Retry recorded metric</button>}<Status {...result} localRetry>{result.data&&<div className="answer-source"><h4>Exact recorded measurement</h4><dl><dt>Recorded value</dt><dd>{result.data.metric.value_json==null?"Not recorded":String(result.data.metric.value_json)}</dd><dt>Source commit</dt><dd>{String(result.data.metric.source_commit_seq??"Not recorded")}</dd><dt>Definition</dt><dd>{result.data.definitions.find(d=>d.id===result.data!.metric.definition_id)?.name||"Unavailable"}</dd></dl></div>}</Status></div>;
}
function Metric({item, run, readView, onEvidence}: {item: CompiledMetric; run: Run; readView: RecordData; onEvidence?: () => void}) {
  const m = item.model;
  const [inspect,setInspect]=useState(false);
  return <section className={`run-outcome answer-${item.section.priority}`} aria-label={m.label}>
    <h3>{m.label}</h3>
    <strong className="answer-value">{m.value == null ? "Unavailable" : m.unit === "boolean" ? (m.value === 1 ? "Yes" : "No") : formatOutcome({value:m.value, units:m.unit, display_units:m.display_unit, display_divisor:m.display_divisor},run)}</strong>
    {m.reason && <p>{m.reason}</p>}
    <details><summary>Definition &amp; evidence</summary><p>{m.description}</p><small>{m.scope} · measurement version {m.metric_version}</small>
      {m.evidence && <><p>Recorded {m.evidence.kind}: <code>{m.evidence.id}</code></p>{m.evidence.kind==="metric"&&<><button onClick={()=>setInspect(v=>!v)} aria-expanded={inspect}>{inspect?"Hide recorded metric":"Inspect recorded metric"}</button>{inspect&&<MetricEvidence run={run} readView={readView} id={m.evidence.id}/>}</>}{onEvidence&&<button onClick={onEvidence}>Open technical evidence</button>}</>}
    </details>
  </section>;
}

export function ResearchAnswer({view,run,readView,onEvidence}: {view: CompiledView;run:Run;readView:RecordData;onEvidence?:()=>void}) {
  return <div className="run-outcomes research-answer" aria-label="Research answers">
    <div className="answer-question"><h2>{view.question}</h2><p>Full-run recorded results. {run.status !== "completed" ? "Evidence may be partial." : "This run alone does not establish a treatment effect."}</p>
      {view.limitations.map((text,i)=><p key={i} className="muted">{text}</p>)}
    </div>
    {view.primary.map(item=><Metric item={item} key={item.section.id} run={run} readView={readView} onEvidence={onEvidence}/>)}
    {view.context.length>0&&<div className="answer-supporting" aria-label="Supporting measurements">{view.context.map(item=><Metric item={item} key={item.section.id} run={run} readView={readView} onEvidence={onEvidence}/>)}</div>}
    {view.advanced.length>0&&<details className="answer-additional" open={!view.primary.length&&!view.context.length}><summary>All other measurements ({view.advanced.length})</summary><div className="answer-supporting">{view.advanced.map(item=><Metric item={item} key={item.section.id} run={run} readView={readView} onEvidence={onEvidence}/>)}</div></details>}
    {!view.primary.length&&!view.context.length&&!view.advanced.length&&<p>No numeric outcomes are declared for this run; inspect the recorded timeline and evidence.</p>}
  </div>;
}
