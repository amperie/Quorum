import { useEffect, useRef, useState } from "react";
import { api, panels, post, q, query } from "./runtime";
import { SpaceDescription } from "./space-description-card";
import type { PageState, RecordData, Run } from "./types";
import { listPage } from "./navigation";
import { AgentsSpaces } from "./agents-spaces";
import { runLabel } from "./run-label";
import { TimelinePanels, TaskPanels } from "./task-panels";
import { CriticalTimeline } from "./critical-timeline";
import { decisionAxis } from "./decision-axis";
import { RunSummary } from "./run-summary";
import { RunOutcomes } from "./run-outcomes";
import { CriticalSpaceFlow } from "./critical-space-flow";
import { compileResearchView, panelsIn } from "./presentation/compile";
import { ResearchAnswer } from "./presentation/research-answer";
import { runRenderers } from "./presentation/registry";

export function CriticalRun({ run, view, navigate, explanation }: {run: Run; view: RecordData; navigate: (page: PageState) => void; explanation:RecordData}) {
  const compiled=compileResearchView(explanation.data.research_views?.[run.id],run.id,view.revision);
  const declaredPanels=(explanation.data.presentation?.panels||[]) as Array<RecordData & {key:string}>;
  const timelinePanels=panelsIn(declaredPanels,compiled?.ui,"timeline"), resultPanels=panelsIn(declaredPanels,compiled?.ui,"results");
  const extension=compiled?.ui.run_extension, RunExtension=extension?runRenderers.get(extension.key):undefined;
  const heading=useRef<HTMLHeadingElement>(null);
  useEffect(()=>heading.current?.focus(),[run.id]);
  const [kind, setKind] = useState("summary"), [actor, setActor] = useState("");
  const [summaryAvailable,setSummaryAvailable]=useState(true);
  useEffect(()=>{setSummaryAvailable(true);setKind("summary");},[run.id]);
  const [cursor, setCursor] = useState<string|null>(null), [next, setNext] = useState<string|null>(null);
  const [rows, setRows] = useState<RecordData[]>([]), [error, setError] = useState(""), [loading, setLoading] = useState(false);
  const [detail, setDetail] = useState<RecordData|null>(null);
  const [job, setJob] = useState<RecordData|null>(null);
  const [time, setTime] = useState<string|null>(null);
  const [routine, setRoutine] = useState(false);
  const [timelineKind,setTimelineKind]=useState("timeline");
  const [descriptors,setDescriptors]=useState<RecordData|null>(null);
  const boundaries=descriptors?.decision_axis;
  const axis=decisionAxis(boundaries,run.horizon);
  const displayRun={...run,decision_axis:boundaries};
  useEffect(()=>{
    const controller=new AbortController();
    void api(`/runs/${run.id}/views?${query({view})}`,{signal:controller.signal})
      .then(r=>{if(!controller.signal.aborted)setDescriptors(r.data);})
      .catch((e:Error)=>{if(!controller.signal.aborted)setError(e.message);});
    return ()=>controller.abort();
  },[run.id,view]);
  const charts = useRef<HTMLDivElement>(null), request = useRef(0);
  const dialog = useRef<HTMLDialogElement>(null), evidence = useRef<HTMLDivElement>(null);
  const spaces = run.config_json?.engine?.information_spaces?.spaces || [];
  useEffect(() => {
    if (!detail) return;
    if (dialog.current && !dialog.current.open) dialog.current.showModal();
    evidence.current?.replaceChildren(q.evidenceDetails("Raw recorded evidence", detail));
  }, [detail]);
  useEffect(() => {
    let active = true;
    const update = () => void api(`/runs/${run.id}/archive-job?${query({view})}`)
      .then(r => {if(active) setJob(r.data);}).catch((e: Error) => {if(active) setError(e.message);});
    update(); const timer = window.setInterval(update, 5000);
    return () => {active = false; window.clearInterval(timer);};
  }, [run.id, view]);
  useEffect(() => {
    q.state.active = run.id; q.state.view = view; ++q.state.detailEpoch;
    q.state.metricDefinitions = new Map();
    return () => { ++q.state.detailEpoch; q.state.view = null; };
  }, [run.id, view]);
  useEffect(() => {
    let active = true;
    setError(""); setLoading(true); setDetail(null);
    if (["summary","state_fact","information_space","communication","delivery","extension","results"].includes(kind)) {
      setRows([]); setNext(null); setLoading(false);
    } else if (kind === "charts") {
      void panels.mountRunCharts(charts.current, {...run, axis_mode: "steps"}, view, q.state.detailEpoch,
        async (selected: string) => {setTime(String(selected)); setCursor(null); setKind("event");})
        .catch((e: Error) => {if(active) setError(e.message);}).finally(() => {if(active) setLoading(false);});
    } else {
      void api<RecordData[]>(`/runs/${run.id}/critical-analysis?${query({view, kind:kind==="event"?timelineKind:kind, routine, actor_id: actor || null, cursor, limit: 50, start_us: time || "0", end_us: time&&axis.enabled?String(axis.boundary(axis.input(time),true)):time})}`)
        .then(result => {if(active) {setRows(result.data); setNext(result.page?.next_cursor || null);}})
        .catch((e: Error) => {if(active) setError(e.message);}).finally(() => {if(active) setLoading(false);});
    }
    return () => {active = false; ++request.current;};
  }, [run, view, kind, actor, cursor, time, routine, boundaries, timelineKind]);
  const inspect = async (row: RecordData) => {
    const current = ++request.current;
    setDetail({metadata: row.payload});
    if (!row.payload.content_key) return;
    try {
      const result = await api(`/runs/${run.id}/critical-content/${row.payload.content_key}?${query({view})}`);
      if(current === request.current) setDetail({metadata: row.payload, content: result.data});
    } catch(e) {if(current === request.current) setError((e as Error).message);}
  };
  return <section id="detail" className="detail critical-run">
    <div className="detail-heading"><h1 ref={heading} tabIndex={-1}>{runLabel(run)}</h1><button onClick={() => navigate(listPage(q.state.page))}>Back to runs</button></div>
    <p>{run.config_json?.description}</p>
    <div className="facts"><span>Simulation: <strong>{run.status}</strong></span><span>Critical analysis: <strong>{run.analysis_coverage.critical}</strong></span>
      <span>Archive: <strong>{run.analysis_coverage.archive}</strong></span><span>History: <strong>{run.analysis_coverage.history}</strong></span></div>
    <p>{job?.status === "succeeded" ? <button onClick={() => window.location.reload()}>Open materialized history</button> : <button
      disabled={job?.status === "queued" || job?.status === "running"}
      onClick={() => void post(`/runs/${run.id}/materialize-archive`, view).then(r => setJob(r.data)).catch((e: Error) => setError(e.message))}>
      {job?.status === "queued" || job?.status === "running" ? "Preparing full history…" : "Materialize full history"}</button>}
      {job?.status === "failed" && <span role="alert"> Materialization failed ({job.error}). The archive is retained; retry is available.</span>}</p>
    <nav className="workspace-tabs story-tabs" aria-label="Run detail views">
      {[["summary", "Summary"], ["event", "Timeline & decisions"], ["information_space", "Agents & spaces"], ["charts", "Charts"], ["state_fact", "Outcomes"], ["communication", "Communications"], ...(resultPanels.length?[["results","Results & evidence"]]:[]), ...(extension?[["extension",extension.label]]:[])].filter(([value])=>value!=="summary"||summaryAvailable).map(([value,label]) =>
        <button key={value} aria-pressed={kind === value} className={kind === value ? "active" : ""} onClick={() => {setKind(value); setCursor(null); setTime(null); setActor("");}}>{label}</button>)}
    </nav>
    {kind === "summary" && <>{compiled&&<ResearchAnswer view={compiled} run={run} readView={view}/>}<RunSummary run={run} view={view} descriptors={descriptors} onUnavailable={()=>{if(!compiled){setSummaryAvailable(false);setKind("event");}}}/></>}
    {kind === "information_space" && <AgentsSpaces run={displayRun} view={view} axis={boundaries}/>}
    {kind === "results" && <TaskPanels key={run.id} runId={run.id} view={view} panels={resultPanels}/>}
    {kind === "extension" && (RunExtension?<RunExtension runId={run.id} view={view} axis={boundaries} horizon={run.horizon} axisMode="steps"/>:<p>Registered view unavailable. Use recorded outcomes and technical evidence.</p>)}
    {kind === "state_fact" && <RunOutcomes run={run} view={view}/>}
    {(kind === "communication" || kind === "delivery") && <CriticalSpaceFlow run={displayRun} view={view}/>}
    {kind === "event" && <section aria-label="Recorded timeline"><h2>Timeline &amp; decisions</h2>
      <p>Follow the timeline from top to bottom. Select a marker or event to inspect its details.</p>
      <div className="activity-controls critical-timeline-controls">
      <label>Timeline events<select aria-label="Timeline events" value={timelineKind} onChange={e=>{setTimelineKind(e.target.value);setCursor(null);}}><option value="timeline">Events and model calls</option><option value="event">Events only</option><option value="model_call">Model calls only</option></select></label>
      <label className="routine-toggle"><input type="checkbox" checked={routine} onChange={e => {setRoutine(e.target.checked); setCursor(null);}}/> Show routine events</label>
      <label>{axis.enabled?"Inspect round":"Inspect simulation time (seconds)"}<input type="number" min="0" max={axis.enabled?axis.count:Number(run.horizon)/1000000} step={axis.enabled?"1":"any"} value={time == null ? "" : axis.enabled?axis.input(time):Number(time)/1000000}
        onChange={e => {try {setTime(e.target.value === "" ? null : axis.enabled?String(axis.boundary(e.target.value)):String(Math.round(Number(e.target.value)*1000000))); setCursor(null);}catch(e){setError((e as Error).message);}}}/></label>
      </div>
    </section>}
    {kind === "event" && <TimelinePanels runId={run.id} view={view} panels={timelinePanels}/>}
    <div className="inspection-controls" hidden={["state_fact","summary","communication","delivery","information_space","extension","results"].includes(kind)}>
      {kind !== "communication" && kind !== "delivery" && <label>Show <select aria-label="Analysis section" value={kind} onChange={e => {setKind(e.target.value); setCursor(null);}}>
        {[["state_fact", "Outcomes"], ["charts", "Charts"], ["event", "Timeline & decisions"], ["communication", "Communications"],
          ["delivery", "Deliveries"], ["information_space", "Information spaces"], ["information_route", "Actual transformations"]].map(([value,label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>}
      {!["charts","state_fact","communication"].includes(kind) && <label>Agent <select aria-label="Agent filter" value={actor} onChange={e => {setActor(e.target.value); setCursor(null);}}><option value="">All agents</option>
        {(run.config_json?.actors || []).map((a: RecordData) => <option key={a.actor_id}>{a.actor_id}</option>)}</select></label>}
    </div>
    {time && <p>Selected: {axis.label(time,q.seconds)} <button onClick={() => {setTime(null); setCursor(null);}}>Clear time filter</button></p>}
    {error && <p role="alert">{error}</p>}{loading && <p role="status">Loading analysis…</p>}
    <div ref={charts} hidden={kind !== "charts"}/>
    {!["summary","charts","state_fact","information_space","communication","delivery","extension","results"].includes(kind) && !loading && <>
      {!rows.length && <p>{next ? "No matching records on this page. Continue to the next page." : "No records for this selection."}</p>}
      {kind === "event" ? <CriticalTimeline key={`${actor}:${cursor}:${time}:${routine}:${timelineKind}`} rows={rows} run={displayRun} view={view}/> : rows.map(row => {
        const value = row.payload, space = spaces.find((s: RecordData) => s.space_id === row.space_id);
        return <article key={row.id} className="evidence-card">
          <h3>{value.presentation?.title || value.label || value.type || value.purpose || row.kind}</h3>
          <p>{row.actor_id || "Run"} · {axis.label(row.time_us,q.seconds)} · {value.status || value.stage || value.reason_code || ""}</p>
          {value.value != null && <p>{String(value.value)} {value.units || ""}</p>}
          {value.presentation?.fields && <dl>{Object.entries(value.presentation.fields).map(([label,text]) => <div key={label}><dt>{label}</dt><dd>{String(text)}</dd></div>)}</dl>}
          {space && <SpaceDescription space={space}/>}
          <button onClick={() => void inspect(row)}>Inspect recorded details</button>
        </article>;
      })}
      <button disabled={!cursor} onClick={() => setCursor(null)}>First page</button>{" "}
      <button disabled={!next} onClick={() => setCursor(next)}>Next page</button>
    </>}
    {detail && <dialog ref={dialog} className="evidence-dialog" aria-label="Recorded details" onCancel={() => {++request.current; setDetail(null);}}>
      <button onClick={() => {++request.current; setDetail(null);}}>Close details</button><h2>Recorded details</h2>
      {detail.content?.fields?.request?.fields && <>
        <details><summary>Framework system prompt</summary><pre>{detail.content.fields.request.fields.system_prompt}</pre></details>
        <details><summary>Agent prompt</summary><pre>{detail.content.fields.request.fields.prompt}</pre></details>
        <details><summary>Conversation history</summary><pre>{JSON.stringify(detail.content.fields.request.fields.history, null, 2)}</pre></details>
        <details><summary>Recorded result</summary><pre>{JSON.stringify(detail.content.fields.result, null, 2)}</pre></details>
      </>}
      <div ref={evidence}/>
    </dialog>}
  </section>;
}
