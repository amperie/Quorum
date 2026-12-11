import { useEffect, useRef, useState } from "react";
import { api, panels, post, q, query } from "./runtime";
import { SpaceDescription } from "./space-description-card";
import type { PageState, RecordData, Run } from "./types";
import { listPage } from "./navigation";
import { AgentsSpaces } from "./agents-spaces";
import { runLabel } from "./run-label";

export function CriticalRun({ run, view, navigate }: {run: Run; view: RecordData; navigate: (page: PageState) => void}) {
  const [kind, setKind] = useState("event"), [actor, setActor] = useState("");
  const [cursor, setCursor] = useState<string|null>(null), [next, setNext] = useState<string|null>(null);
  const [rows, setRows] = useState<RecordData[]>([]), [error, setError] = useState(""), [loading, setLoading] = useState(false);
  const [detail, setDetail] = useState<RecordData|null>(null);
  const [job, setJob] = useState<RecordData|null>(null);
  const [time, setTime] = useState<string|null>(null);
  const [routine, setRoutine] = useState(false);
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
    if (kind === "charts") {
      void panels.mountRunCharts(charts.current, {...run, axis_mode: "steps"}, view, q.state.detailEpoch,
        async (selected: string) => {setTime(String(selected)); setCursor(null); setKind("event");})
        .catch((e: Error) => {if(active) setError(e.message);}).finally(() => {if(active) setLoading(false);});
    } else {
      void api<RecordData[]>(`/runs/${run.id}/critical-analysis?${query({view, kind, routine, actor_id: actor || null, cursor, limit: 50, start_us: time || "0", end_us: time})}`)
        .then(result => {if(active) {setRows(result.data); setNext(result.page?.next_cursor || null);}})
        .catch((e: Error) => {if(active) setError(e.message);}).finally(() => {if(active) setLoading(false);});
    }
    return () => {active = false; ++request.current;};
  }, [run, view, kind, actor, cursor, time, routine]);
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
    <div className="detail-heading"><h1>{runLabel(run)}</h1><button onClick={() => navigate(listPage(q.state.page))}>Back to runs</button></div>
    <p>{run.config_json?.description}</p>
    <div className="facts"><span>Simulation: <strong>{run.status}</strong></span><span>Critical analysis: <strong>{run.analysis_coverage.critical}</strong></span>
      <span>Archive: <strong>{run.analysis_coverage.archive}</strong></span><span>History: <strong>{run.analysis_coverage.history}</strong></span></div>
    <p>Timeline, charts, communications, and model calls use indexed records. Full snapshots and replay require loading the archived history.</p>
    <p>{job?.status === "succeeded" ? <button onClick={() => window.location.reload()}>Open materialized history</button> : <button
      disabled={job?.status === "queued" || job?.status === "running"}
      onClick={() => void post(`/runs/${run.id}/materialize-archive`, view).then(r => setJob(r.data)).catch((e: Error) => setError(e.message))}>
      {job?.status === "queued" || job?.status === "running" ? "Preparing full history…" : "Materialize full history"}</button>}
      {job?.status === "failed" && <span role="alert"> Materialization failed ({job.error}). The archive is retained; retry is available.</span>}</p>
    <nav className="workspace-tabs story-tabs" aria-label="Run detail views">
      {[["event", "Timeline & decisions"], ["information_space", "Agents & spaces"], ["charts", "Charts"], ["state_fact", "Outcomes"], ["model_call", "Model calls"], ["communication", "Communications"]].map(([value,label]) =>
        <button key={value} aria-pressed={kind === value} className={kind === value ? "active" : ""} onClick={() => {setKind(value); setCursor(null); setTime(null); setActor("");}}>{label}</button>)}
    </nav>
    {kind === "information_space" && <AgentsSpaces run={run} view={view} axis={null}/>}
    {kind === "event" && <section aria-label="Recorded timeline"><h2>Timeline &amp; decisions</h2>
      <p>Events are ordered by simulation time. Select an event to inspect its recorded details.</p>
      <label><input type="checkbox" checked={routine} onChange={e => {setRoutine(e.target.checked); setCursor(null);}}/> Show routine events</label>
      <label>Inspect simulation time (seconds)<input type="number" min="0" max={Number(run.horizon)/1000000} step="any" value={time == null ? "" : Number(time)/1000000}
        onChange={e => {setTime(e.target.value === "" ? null : String(Math.round(Number(e.target.value)*1000000))); setCursor(null);}}/></label>
    </section>}
    <div className="inspection-controls">
      <label>Show <select aria-label="Analysis section" value={kind} onChange={e => {setKind(e.target.value); setCursor(null);}}>
        {[["state_fact", "Outcomes"], ["charts", "Charts"], ["event", "Activity"], ["model_call", "Model calls"], ["communication", "Communications"],
          ["delivery", "Deliveries"], ["information_space", "Information spaces"], ["information_route", "Actual transformations"]].map(([value,label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
      {kind !== "charts" && <label>Agent <select aria-label="Agent filter" value={actor} onChange={e => {setActor(e.target.value); setCursor(null);}}><option value="">All agents</option>
        {(run.config_json?.actors || []).map((a: RecordData) => <option key={a.actor_id}>{a.actor_id}</option>)}</select></label>}
    </div>
    {time && <p>Chart selection: {q.seconds(time, run.horizon)} <button onClick={() => {setTime(null); setCursor(null);}}>Clear time filter</button></p>}
    {error && <p role="alert">{error}</p>}{loading && <p role="status">Loading analysis…</p>}
    <div ref={charts} hidden={kind !== "charts"}/>
    {kind !== "charts" && !loading && <>
      {!rows.length && <p>{next ? "No matching records on this page. Continue to the next page." : "No records for this selection."}</p>}
      {rows.map(row => {
        const value = row.payload, space = spaces.find((s: RecordData) => s.space_id === row.space_id);
        return <article key={row.id} className="evidence-card">
          <h3>{value.presentation?.title || value.label || value.type || value.purpose || row.kind}</h3>
          <p>{row.actor_id || "Run"} · {q.seconds(row.time_us, run.horizon)} · {value.status || value.stage || value.reason_code || ""}</p>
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
