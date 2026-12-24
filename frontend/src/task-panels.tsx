import { useEffect, useRef, useState } from "react";
import type { ComponentType } from "react";
import { Status, useResource } from "./components";
import { api, q, query } from "./runtime";
import type { RecordData } from "./types";
import { evidenceBox } from "./event-detail";
import "./task-panels.css";

type RowProps = { row: RecordData };
const viewers = new Map<string, ComponentType<RowProps>>();
// Installed frontend extensions register at build time, never from recorded code.
export function registerTaskViewer(name: string, viewer: ComponentType<RowProps>) {
  if (viewers.has(name)) throw new Error(`Duplicate task viewer: ${name}`);
  viewers.set(name, viewer);
}

function Fields({ row }: RowProps) {
  return <><dl>{Object.entries(row.fields || {}).map(([key,value])=><div key={key}><dt>{key}</dt><dd>{value==null?"Not recorded":String(value)}</dd></div>)}</dl>
    {Array.isArray(row.items)&&row.items.length>0&&<ul>{row.items.map((item:unknown,i:number)=><li key={i}>{String(item)}</li>)}</ul>}</>;
}
function Schedule({row}:RowProps) {
  const slots=(Array.isArray(row.slots)?row.slots:[]).filter((s:RecordData)=>s&&Number.isFinite(s.start)&&Number.isFinite(s.duration)&&s.start>=0&&s.duration>0);
  const end=Math.max(1,Number.isFinite(row.scale_end)?row.scale_end:0,...slots.map((s:RecordData)=>s.start+s.duration));
  return <><Fields row={row}/><p>{row.scale_end?"All proposals use the same task-time scale.":"This proposal uses its own task-time scale."} Labels show each job’s start and finish.</p>
    {slots.map((s:RecordData,i:number)=><div className="task-schedule" key={i}><span>{s.job_id}: {s.start}–{s.start+s.duration}</span><div><span style={{marginLeft:`${100*s.start/end}%`,width:`${100*s.duration/end}%`}}/></div></div>)}</>;
}
function Diff({row}:RowProps) {
  const ref=useRef<HTMLDivElement>(null);
  useEffect(()=>{ref.current!.replaceChildren(evidenceBox("Patch",row.diff),evidenceBox("Original file",row.before),evidenceBox("Proposed file",row.after),...(row.details?[evidenceBox("Version identifiers",row.details)]:[]));},[row]);
  return <><Fields row={row}/><div ref={ref}/></>;
}
registerTaskViewer("table",Fields);
registerTaskViewer("schedule",Schedule);
registerTaskViewer("code-diff",Diff);

function Page({runId,view,panel}:{runId:string;view:RecordData;panel:RecordData}) {
  const [offset,setOffset]=useState(0), [downloadError,setDownloadError]=useState("");
  const [focus,setFocus]=useState<string|null>(null), [retry,setRetry]=useState(0);
  const root=useRef<HTMLDivElement>(null);
  const result=useResource(async signal=>{
    try { return (await api(`/runs/${runId}/panels/${panel.key}?${query({view,offset,limit:25,focus})}`,{signal})).data; }
    catch(error) { if ((error as {status?:number}).status===404) return {unrecorded:true}; throw error; }
  },[runId,view,panel.key,offset,focus,retry]);
  const data=result.data, Viewer=viewers.get(panel.viewer);
  useEffect(()=>{if(data&&focus){const row=root.current?.querySelector<HTMLDetailsElement>(`[data-record-id="${CSS.escape(focus)}"]`);if(row){row.open=true;row.querySelector<HTMLElement>('summary')?.focus();row.scrollIntoView({block:'nearest'});}}},[data,focus]);
  const move=(next:number)=>{setFocus(null);setOffset(next);};
  const download=async()=>{try{const blob=await q.api(`/artifacts/${data!.artifact_id}/content?${query({view})}`,{binary:true});const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=panel.artifact.replace(/[^a-zA-Z0-9_.-]/g,"_");a.click();setTimeout(()=>URL.revokeObjectURL(url),10000);setDownloadError("");}catch(error){setDownloadError(String(error));}};
  if(data?.unrecorded)return <p>This run has no recorded evidence for this panel.</p>;
  return <div ref={root}>{result.error&&<button onClick={()=>setRetry(n=>n+1)}>Retry evidence</button>}<Status {...result}>{data&&<><h3>{panel.label}</h3><p>Recorded results for the full run. Timeline filters do not change this evidence.</p>
    <button onClick={download}>Download complete evidence</button>{downloadError&&<p role="alert">{downloadError}</p>}
    {(data.unsupported||panel.schema_version!==1||!Viewer)?<p>This viewer or evidence version is not supported. Download the recorded data to inspect it.</p>:<>
      <p>{data.total} recorded entries · showing {data.total?data.offset+1:0}–{Math.min(data.offset+25,data.total)}</p>
      {!data.total&&<p>No entries were recorded for this panel.</p>}
      {data.rows.map((row:RecordData,i:number)=><details className="task-result" data-record-id={row.id} key={`${data.offset}:${i}`}><summary>{String(row.title||`Entry ${data.offset+i+1}`)}{row.status&&<span className="task-result-status">{String(row.status)}</span>}</summary><p>{String(row.description||"")}</p><Viewer row={row}/>
        {Array.isArray(row.parents)&&row.parents.length>0&&<div className="evidence-tools"><span>Based on these earlier versions:</span>{row.parents.map((parent:string)=><button key={parent} onClick={()=>setFocus(parent)}>Open {parent}</button>)}</div>}
      </details>)}
      <div className="evidence-tools"><button disabled={!data.offset} onClick={()=>move(Math.max(0,data.offset-25))}>Previous entries</button><button disabled={data.offset+25>=data.total} onClick={()=>move(data.offset+25)}>Next entries</button></div>
    </>}
  </>}</Status></div>;
}

export function TaskPanels({runId,view,panels}:{runId:string;view:RecordData;panels:RecordData[]}) {
  const [selected,setSelected]=useState(panels[0]?.key);
  const panel=panels.find(p=>p.key===selected)||panels[0];
  if(!panel)return <p>No task-specific panels are declared.</p>;
  return <section className="task-panels"><h2>Results & evidence</h2><nav aria-label="Evidence panels">{panels.map(p=><button key={p.key} aria-pressed={p.key===panel.key} onClick={()=>setSelected(p.key)}>{p.label}</button>)}</nav>
    <Page key={`${runId}:${panel.key}`} runId={runId} view={view} panel={panel}/></section>;
}

export function TimelinePanels({runId,view,panels}:{runId:string;view:RecordData;panels:RecordData[]}) {
  return <>{panels.map(panel=><TimelinePanel key={`${runId}:${panel.key}`} runId={runId} view={view} panel={panel}/>)}</>;
}
function TimelinePanel({runId,view,panel}:{runId:string;view:RecordData;panel:RecordData}) {
  const [open,setOpen]=useState(false);
  return <details className="task-panels" onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>{panel.label}</summary>
    {open && <Page runId={runId} view={view} panel={panel}/>}
  </details>;
}
