import { useEffect, useState } from "react";
import { decisionAxis } from "./decision-axis";
import { api, q, query } from "./runtime";
import type { RecordData, Run } from "./types";

export function AgentState({ run, view, title, inspect }: {
  run: Run; view: RecordData; title: string; inspect: (event: RecordData) => void;
}) {
  const [rows, setRows] = useState<RecordData[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [actor, setActor] = useState("");
  const [perspective, setPerspective] = useState("agent");
  const [index, setIndex] = useState(0);
  const [key, setKey] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let alive = true;
    setLoading(true); setError(""); setRows([]);
    void api<RecordData[]>(`/runs/${run.id}/agent-state-history?${query({ view })}`)
      .then(({ data }) => { if (alive) { setRows(data); setPerspective(data[0]?.perspective || "agent"); setActor(data[0]?.actor_id || ""); setIndex(0); setKey(""); } })
      .catch((e: Error) => { if (alive) setError(e.message); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [run.id, view, retry]);
  if (loading) return <p>Loading recorded agent inventories…</p>;
  if (error) return <p role="alert">Could not load inventories: {error} <button onClick={() => setRetry(retry + 1)}>Retry</button></p>;
  if (!rows.length) return <p>No agent state facts are available in this run’s recorded decision inputs.</p>;
  const scoped = rows.filter(row => row.perspective === perspective);
  const history = scoped.filter(row => row.actor_id === actor);
  const selected = history[Math.min(index, history.length - 1)];
  const facts: RecordData[] = selected?.facts || [];
  const choices = [...new Map<string, RecordData>(history.flatMap(row => row.facts)
    .filter(fact => fact.number != null).map(fact => [fact.key, fact])).values()];
  const metric = choices.find(fact => fact.key === key) || choices[0];
  const samples = history.map((row, i) => ({ row, i, fact: row.facts.find((fact: RecordData) => fact.key === metric?.key) }))
    .filter(sample => Number.isSafeInteger(sample.fact?.number));
  const min = Math.min(...samples.map(s => s.fact.number)), max = Math.max(...samples.map(s => s.fact.number));
  const axis = decisionAxis(run.decision_axis, run.horizon, run.axis_mode || "steps");
  const formatTime = (time: string | bigint) => axis.label(time, q.seconds);
  const first = BigInt(history[0].time_us), last = BigInt(history[history.length - 1].time_us);
  const x = (time: string) => 65 + Number((BigInt(axis.position(time)) - BigInt(axis.position(first))) * 700000n / (BigInt(axis.position(last)) - BigInt(axis.position(first)) || 1n)) / 1000;
  const y = (value: number) => 180 - (value - min) * 140 / (max - min || 1);
  return <section className="agent-state">
    <h2>{title} over {axis.enabled ? "rounds" : "time"}</h2>
    {!axis.enabled && <p className="muted">{run.axis_mode === "time" ? "Simulation time selected." : "Round boundaries unavailable or ambiguous; showing simulation time."}</p>}
    <p>{perspective === "agent" ? "Recorded agent inputs reflect information delivered through the agent’s information spaces, including delays or redactions." : "Researcher-only world snapshots show recorded account balances. These values were not necessarily available in the agent’s information spaces."} No state is inferred between observations. These controls are independent of the shared activity filters.</p>
    <div className="activity-controls">
      <label>Evidence source <select aria-label="Inventory evidence source" value={perspective} onChange={e => {
        setPerspective(e.target.value); setActor(rows.find(row => row.perspective === e.target.value)?.actor_id || ""); setIndex(0); setKey("");
      }}>{[...new Set(rows.map(row => row.perspective))].map(source => <option key={source} value={source}>{source === "agent" ? "Delivered agent inputs" : "Researcher world snapshots"}</option>)}</select></label>
      <label>Agent <select aria-label="Inventory agent" value={actor} onChange={e => { setActor(e.target.value); setIndex(0); setKey(""); }}>
        {[...new Set(scoped.map(row => row.actor_id))].map(id => <option key={id}>{id}</option>)}
      </select></label>
      <label>Recorded decision <input aria-label="Inventory decision" type="range" min="0" max={history.length - 1} value={index} onChange={e => setIndex(Number(e.target.value))} /></label>
      <button disabled={index === 0} onClick={() => setIndex(index - 1)}>Previous observation</button>
      <button disabled={index >= history.length - 1} onClick={() => setIndex(index + 1)}>Next observation</button>
    </div>
    <p>Observation {index + 1} of {history.length} · {perspective === "agent" ? "input" : "snapshot"} recorded at {formatTime(selected.time_us)} · commit {selected.commit_seq}</p>
    {selected.event_id && <button onClick={() => inspect({ source_run_id: selected.source_run_id, id: selected.event_id })}>Open this decision in timeline</button>}
    <div className="table-wrap"><table><thead><tr><th>Account fact</th><th>Value</th><th>Account observation time</th></tr></thead>
      <tbody>{facts.map(fact => <tr key={fact.key}><td>{fact.label}</td><td>{fact.value}</td><td>{fact.observed_at_us == null ? (perspective === "researcher" ? formatTime(selected.time_us) : "Not recorded") : formatTime(fact.observed_at_us)}</td></tr>)}</tbody>
    </table></div>
    {!!choices.length && <><label>History <select aria-label="Inventory history metric" value={metric.key} onChange={e => setKey(e.target.value)}>
      {choices.map(fact => <option key={fact.key} value={fact.key}>{fact.label}</option>)}
    </select></label>
    <p>{metric.label} · {metric.units}. Each point is a recorded observation; select a point to inspect its inventory. No interpolation between observations.</p>
    {!samples.length ? <p>Values exceed the chart’s numeric precision; use the exact table values.</p> : <svg viewBox="0 0 800 225" role="group" aria-label={`${actor} ${metric.label} history`} style={{ width: "100%", maxWidth: 1000 }}>
      <text x="5" y="40">{max}</text><text x="5" y="180">{min}</text>
      <line x1="65" x2="765" y1="190" y2="190" stroke="currentColor" />
      <text x="65" y="215">{formatTime(first)}</text><text x="765" y="215" textAnchor="end">{formatTime(last)}</text>
      {samples.map(({ row, fact, i }) => <circle key={i} cx={x(row.time_us)} cy={y(fact.number)} r={i === index ? 6 : 4} fill={i === index ? "#b85b21" : "#254edb"} tabIndex={0} role="button"
        aria-label={`${formatTime(row.time_us)}: ${fact.value}`} onClick={() => setIndex(i)} onKeyDown={e => { if (["Enter", " "].includes(e.key)) { e.preventDefault(); setIndex(i); } }}>
        <title>{formatTime(row.time_us)}: {fact.value}</title>
      </circle>)}
    </svg>}</>}
  </section>;
}
