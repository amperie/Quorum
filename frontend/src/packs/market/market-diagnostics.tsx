import { useState } from "react";
import { Status, useResource } from "../../components";
import { api, q, query } from "../../runtime";
import type { RecordData } from "../../types";
import "./market-diagnostics.css";
import { decisionAxis } from "../../decision-axis";
import { formatSimTime } from "../../format";
type TimeLabel = (value: string | number) => string;

const number = (v: number | null | undefined) => v == null ? "Not defined" : v.toLocaleString(undefined, { maximumFractionDigits: 6 });
const percent = (v: number | null | undefined) => v == null ? "No opportunity" : `${number(Math.round(v*100)/100)}%`;
const label = (s: string) => s.replaceAll("_", " ");

function Heatmap({cells, choose, selected, timeBinned = false, timeLabel = value => formatSimTime(value)}: {timeLabel?:TimeLabel; timeBinned?: boolean; cells: RecordData[]; choose?: (cell: RecordData) => void; selected?: RecordData | null}) {
  const ordered = timeBinned ? [...cells].sort((a,b)=>a.symbol.localeCompare(b.symbol) || a.period-b.period) : cells;
  return <div className="diagnostic-heatmap-scroll"><div className={`diagnostic-heatmap ${timeBinned ? "time-binned" : ""}`} style={timeBinned ? {gridTemplateColumns:`repeat(${Math.max(1, ...cells.map(c=>c.period+1))}, minmax(95px, 1fr))`} : undefined} aria-label={timeBinned ? "Cumulative efficiency by stock and time period" : "Efficiency by stock and valuation period"}>
    {ordered.map(c => <button key={`${c.period}:${c.symbol}`} disabled={!choose}
      aria-pressed={selected?.period === c.period && selected?.symbol === c.symbol}
      className={c.efficiency_percent == null ? "undefined" : c.efficiency_percent < 0 ? "loss" : c.efficiency_percent >= 90 ? "high" : "low"}
      onClick={() => choose?.(c)}>
      <span>{c.symbol} · Period {c.period + 1}</span>{timeBinned && <small>{timeLabel(c.start_us)}–{timeLabel(c.end_us)}</small>}<strong>{percent(c.efficiency_percent)}</strong>
      <small>Available gains: {number(c.available_minor)} minor units</small>
      <small>Realized: {number(c.realized_minor)} · Remaining: {number(c.available_minor-c.realized_minor)}</small>
    </button>)}
  </div></div>;
}

function Holdings({runId, view, cell}: {runId:string;view:RecordData;cell:RecordData}) {
  const [offset,setOffset] = useState(0);
  const result = useResource(async signal => (await api(`/runs/${runId}/diagnostics?${query({view,section:"holdings",period:cell.period,symbol:cell.symbol,offset})}`,{signal})).data,[runId,view,cell.period,cell.symbol,offset]);
  return <section><h3>{cell.symbol} · Period {cell.period+1} allocation gap</h3>
    <p>Period-end holdings versus one optimal allocation. Researcher knowledge; other agents’ preferences were not shared with traders.</p>
    {"recovery_us" in cell && <p>First 90% capture: {cell.recovery_us == null ? "Not observed before period end (or no opportunity)" : `${number(cell.recovery_us/1e6)} seconds after period start`}. This is first passage, not sustained recovery.</p>}
    <Status {...result}>{result.data && <><div className="table-wrap"><table><thead><tr>{["Agent","Actual shares","Optimal shares","Gap","Next buy value","Last share value"].map(h=><th key={h}>{h}</th>)}</tr></thead>
      <tbody>{result.data.rows.map((r:RecordData)=><tr key={r.agent}><td>{r.agent}</td><td>{r.actual}</td><td>{r.optimal}</td><td>{r.optimal-r.actual}</td><td>{number(r.next_buy_minor)}</td><td>{number(r.last_sell_minor)}</td></tr>)}</tbody></table></div>
      <button disabled={!offset} onClick={()=>setOffset(offset-100)}>Previous holdings</button>
      <button disabled={result.data.next_offset == null} onClick={()=>setOffset(result.data!.next_offset)}>Next holdings</button></>}</Status>
  </section>;
}

function Evidence({runId,view,cell,agents,timeLabel}: {timeLabel:TimeLabel;runId:string;view:RecordData;cell:RecordData|null;agents:string[]}) {
  const [kind,setKind] = useState("");
  const [agent,setAgent] = useState("");
  const [offset,setOffset] = useState(0);
  const [opened,setOpened] = useState<RecordData|null>(null);
  const [error,setError] = useState("");
  const result = useResource(async signal => (await api(`/runs/${runId}/diagnostics?${query({view,section:"events",offset,
    ...(cell ? {period:cell.period,symbol:cell.symbol}:{}),...(kind?{kind}:{}),...(agent?{agent}:{})})}`,{signal})).data,
    [runId,view,cell?.period,cell?.symbol,kind,agent,offset]);
  async function download(row: RecordData) {
    try {
      const blob = row.source_artifact_id ? await q.api(`/artifacts/${row.source_artifact_id}/content?${query({view})}`,{binary:true}) :
        new Blob([JSON.stringify((await api(`/runs/${runId}/events/${row.source_event_id}?${query({view})}`)).data,null,2)],{type:"application/json"});
      const url = URL.createObjectURL(blob), a = document.createElement("a"); a.href=url;a.download=row.source_artifact_id ? "recorded-model-evidence.json" : "recorded-exchange-event.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    } catch(e) {setError((e as Error).message);}
  }
  return <section><h3>Decision and execution evidence</h3>
    <p>Visible opportunities use only delivered quotes and the agent’s own account. They overlap, can race, and must not be added as lost surplus. Clear the stock selection to include news and stock-independent decisions.</p>
    <div className="activity-controls"><label>Diagnostic type<select aria-label="Diagnostic type" value={kind} onChange={e=>{setKind(e.target.value);setOffset(0);setOpened(null);}}>
      <option value="">All types</option>{["visible_offer_not_taken","opportunity_attempted","constrained_offer","unsafe_resting_quote","uncompetitive_quote","harmful_execution","execution","order_accepted","rejection","decision","news_published","news_delivered","news_delivery_skipped","news_observed","offer_during_model_failure"].map(k=><option key={k} value={k}>{label(k)}</option>)}
    </select></label><label>Diagnostic agent<select aria-label="Diagnostic agent" value={agent} onChange={e=>{setAgent(e.target.value);setOffset(0);setOpened(null);}}><option value="">All agents</option>{agents.map(a=><option key={a}>{a}</option>)}</select></label></div>
    <Status {...result}>{result.data && <><p>{result.data.rows.length} evidence records on this page{result.data.next_offset != null ? " · more available" : ""}. Pages may be empty after combined filters.</p>
      <div className="table-wrap"><table><thead><tr>{["Round / time","Agent","Stock","Diagnostic","Action","Evidence"].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>
        {result.data.rows.map((r:RecordData,i:number)=><tr key={i}><td>{timeLabel(r.time_us)}</td><td>{r.agent}</td><td>{r.symbol || "—"}</td><td>{label(r.kind)}</td><td>{r.action || "—"}</td><td><button onClick={()=>setOpened(r)}>Inspect evidence {i+1}</button></td></tr>)}
      </tbody></table></div><button disabled={!offset} onClick={()=>{setOffset(offset-1);setOpened(null);}}>Previous evidence</button>
      <button disabled={result.data.next_offset == null} onClick={()=>{setOffset(result.data!.next_offset);setOpened(null);}}>Next evidence</button></>}</Status>
    {error && <p role="alert">{error}</p>}
    {opened && <aside className="diagnostic-evidence" aria-label="Diagnostic evidence detail"><button onClick={()=>setOpened(null)}>Close evidence</button><h4>{label(opened.kind)}</h4>
      <p>{opened.agent} · {opened.symbol || "All stocks"} · {timeLabel(opened.time_us)}</p>
      <dl>{Object.entries(opened).filter(([k])=>!["source_artifact_id","model_key","request_hash","command_id","event_id","trade_id","commit_sequence","kind","agent","symbol"].includes(k)).map(([k,v])=><div key={k}><dt>{label(k)}</dt><dd>{Array.isArray(v) ? v.join(", ") || "None recorded" : String(v ?? "Unavailable / not observed")}</dd></div>)}</dl>
      <details><summary>Evidence identifiers</summary><dl>{["request_hash","command_id","event_id","trade_id","commit_sequence"].filter(k=>opened[k]!=null).map(k=><div key={k}><dt>{label(k)}</dt><dd>{String(opened[k])}</dd></div>)}</dl></details>
      {opened.reasoning && <p>Explanation reported by the model; not proof of motivation.</p>}
      {opened.source_artifact_id && <button onClick={()=>void download(opened)}>Download original observation and model response</button>}
      {opened.source_event_id && <button onClick={()=>void download(opened)}>Download original exchange event</button>}
    </aside>}
  </section>;
}

function AgentTable({agents}: {agents:RecordData}) {
  return <div className="table-wrap"><table><caption>Trading activity · commands and executions use different counting units; this is not a conversion percentage.</caption><thead><tr>{["Agent / model","Decisions","Holds","Submits","Replacements","Cancels","Rejections","Executions","Visible offers not taken"].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>
    {Object.entries(agents).map(([name,a])=><tr key={name}><td>{name}{a.model && <small>{a.model}</small>}</td>{["decisions","holds","submit","replace","cancel","rejected_commands","executions","visible_offer_not_taken"].map(k=><td key={k}>{number(a[k] ?? 0)}</td>)}</tr>)}
  </tbody></table></div>;
}

function BehaviorRates({agents}: {agents:RecordData}) {
  const rate = (n:number,d:number) => d ? percent(100*n/d) : "Not defined";
  return <div className="table-wrap"><table><caption>Behavioral indicators · denominators differ; offers are visible stock/side observations, not unique trading opportunities.</caption><thead><tr>{["Agent / model","Hold rate","Model failure rate","Visible offer attempt rate","Harmful execution rate","Unsafe quote observations","Uncompetitive quote observations"].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>
    {Object.entries(agents).map(([name,a])=><tr key={name}><td>{name}</td><td>{rate(a.holds||0,a.decisions||0)}</td><td>{rate(a.model_failures||0,a.decisions||0)}</td><td>{rate(a.opportunity_attempted||0,(a.opportunity_attempted||0)+(a.visible_offer_not_taken||0))}</td><td>{rate(a.harmful_executions||0,a.executions||0)}</td><td>{a.unsafe_resting_quote||0}</td><td>{a.uncompetitive_quote||0}</td></tr>)}
  </tbody></table></div>;
}

export function MarketDiagnostics({runId,view,axis,horizon,axisMode}: {runId:string;view:RecordData;axis:RecordData|null;horizon:string;axisMode:string}) {
  const [offset,setOffset] = useState(0),[cell,setCell] = useState<RecordData|null>(null);
  const result = useResource(async signal => (await api(`/runs/${runId}/diagnostics?${query({view,offset})}`,{signal})).data,[runId,view,offset]);
  const data = result.data;
  const clock=decisionAxis(axis,horizon,axisMode),timeLabel:TimeLabel=value=>clock.label(value,formatSimTime);
  return <section className="market-diagnostics"><h2>Allocation diagnostics</h2><p>Researcher-only accounting and recorded decision evidence. Diagnostics have their own stock, period and agent filters.</p>
    <Status {...result}>{data && (data.status !== "ready" ? <p role="status">{data.message}</p> : <>
      <div className="diagnostic-facts">{[["Allocative efficiency",percent(data.efficiency_percent)],["Maximum allocation gains",number(data.available_minor)],["Realized gains from trade",number(data.realized_minor)],["Uncaptured gains",number(data.available_minor-data.realized_minor)]].map(([k,v])=><div key={k}><span>{k}</span><strong>{v}</strong></div>)}</div>
      <p>Gains are in currency minor units. Aggregate efficiency weights periods by available gains. Valuation changes themselves earn no trading gains. Recorded through {timeLabel(data.end_us)} · run {data.run_status}.</p>
      <p>Maximum allocation gains are an upper bound respecting share supply, lot sizes and position limits. Financing, order-book and decision-time constraints are excluded.</p>
      <h3>Where were gains captured?</h3><p>Select a stock and period to inspect holdings and filter evidence. Green: ≥90%; amber: below 90%; red: losses; gray: no opportunity.</p>
      {data.time_binned ? <p>Up to ten equal time periods per stock. Each box shows cumulative realized gains / cumulative available gains through its end; value changes add new opportunities, not trading gains. Boxes are not additive.</p> : <p>Legacy valuation-period view. Rebuild this run’s diagnostics to show ten time periods.</p>}
      <Heatmap cells={data.cells} choose={setCell} selected={cell} timeBinned={data.time_binned} timeLabel={timeLabel}/>
      {(!data.time_binned || data.next_offset != null || offset > 0) && <><button disabled={!offset} onClick={()=>{setOffset(offset-100);setCell(null);}}>Previous periods</button><button disabled={data.next_offset == null} onClick={()=>{setOffset(data.next_offset);setCell(null);}}>Next periods</button></>}
      {cell && <><button onClick={()=>setCell(null)}>Clear stock and period</button><Holdings key={`${cell.symbol}:${cell.period}`} runId={runId} view={view} cell={cell}/></>}
      <h3>Trading activity · full run</h3><AgentTable agents={data.agents}/><BehaviorRates agents={data.agents}/>
      <Evidence key={`${cell?.symbol}:${cell?.period}`} runId={runId} view={view} cell={cell} agents={Object.keys(data.agents)} timeLabel={timeLabel}/>
      <details><summary>Definitions and limitations</summary><ul>{data.limitations.map((s:string)=><li key={s}>{s}</li>)}</ul></details>
    </>)}</Status>
  </section>;
}

function ExperimentData({id}: {id:string}) {
  const [cursor,setCursor] = useState<string|null>(null);
  const [selected,setSelected] = useState<RecordData|null>(null);
  const result = useResource(async signal => (await api(`/experiments/${id}/diagnostics?${query(cursor?{cursor}:{})}`,{signal})).data,[id,cursor]);
  const data = result.data;
  return <Status {...result}>{data && <div className="market-diagnostics"><p>{data.scope} Ready: {data.ready} of {data.runs.length}. Failed/incomplete runs retain their status; compare them separately.</p>
    <div className="table-wrap"><table><thead><tr><th>Run</th><th>Run status</th><th>Diagnostics</th><th>Efficiency</th><th>Available gains</th></tr></thead><tbody>{data.runs.map((r:RecordData)=><tr key={r.run_id}><td><button onClick={()=>q.openRun(r.run_id)}>{r.name} · {r.run_id.slice(0,8)}</button></td><td>{r.run_status}</td><td>{r.status}</td><td>{r.status === "ready" ? percent(r.efficiency_percent) : "Unavailable"}</td><td>{number(r.available_minor)}</td></tr>)}</tbody></table></div>
    <h3>Stock and period comparisons</h3><p>Select a cell to inspect its contributing runs and recovery times.</p><Heatmap cells={data.cells} choose={setSelected} selected={selected}/>{data.cells_truncated && <p>First 100 groups shown. Open individual runs for the remaining periods.</p>}
    {selected && <div className="table-wrap"><table><caption>{selected.symbol} · Period {selected.period+1} contributors</caption><thead><tr><th>Run diagnostics</th><th>Efficiency</th><th>Available gains</th><th>First 90% capture (seconds)</th></tr></thead><tbody>{selected.contributors.map((r:RecordData)=><tr key={r.run_id}><td><a href={"#"+encodeURIComponent(JSON.stringify({experiment:id,run:r.run_id,tab:6}))}>{r.name} · {r.run_id.slice(0,8)}</a></td><td>{percent(r.efficiency_percent)}</td><td>{number(r.available_minor)}</td><td>{r.recovery_us == null ? "Not observed / no opportunity" : number(r.recovery_us/1e6)}</td></tr>)}</tbody></table></div>}
    <h3>Model activity</h3><p>Observational comparison, not causal attribution: counterparties, roles and starting positions also affect results.</p><AgentTable agents={data.models}/><BehaviorRates agents={data.models}/>
    <button disabled={!cursor} onClick={()=>{setCursor(null);setSelected(null);}}>First run page</button><button disabled={!data.next_cursor} onClick={()=>{setCursor(data.next_cursor);setSelected(null);}}>Next run page</button>
  </div>}</Status>;
}

export function ExperimentDiagnostics({id}: {id:string}) {
  const [open,setOpen] = useState(false);
  return <section className="market-diagnostics"><button aria-expanded={open} onClick={()=>setOpen(!open)}>{open ? "Hide" : "Show"} experiment diagnostics</button>
    {open && <ExperimentData key={id} id={id}/>}</section>;
}


