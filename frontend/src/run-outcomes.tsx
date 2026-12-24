import { useState } from "react";
import { api, query } from "./runtime";
import { Status, useResource } from "./components";
import type { RecordData, Run } from "./types";
import "./result-details.css";

export function ReadableSection({section}: {section:RecordData}) {
  return <section><h3>{section.title}</h3>
    {!!Object.keys(section.fields || {}).length && <dl className="result-fields">{Object.entries(section.fields).map(([label,value])=><div key={label}><dt>{label}</dt><dd>{String(value)}</dd></div>)}</dl>}
    {(section.items || []).map((text:string,i:number)=><p key={i}>{text}</p>)}
    {(section.sections || []).map((s:RecordData,i:number)=><ReadableSection key={i} section={s}/>)}
  </section>;
}

function FinalState({run,view}: {run:Run;view:RecordData}) {
  const [cursor,setCursor]=useState<string|null>(null);
  const result=useResource(signal=>api<RecordData[]>(`/runs/${run.id}/final-state-details?${query({view,cursor})}`,{signal}),[run.id,view,cursor]);
  return <Status {...result}>{result.data&&<>
    <div className="result-table"><table><thead><tr><th>Subject</th><th>Recorded fact</th><th>Value</th></tr></thead><tbody>
      {result.data.data.map((f,i)=><tr key={i}><td>{f.subject || "Run"}</td><td>{f.label}</td><td>{f.value}{String(f.value)===String(f.number)&&f.units?` ${f.units}`:""}</td></tr>)}
    </tbody></table></div>
    {!result.data.data.length&&<p>No final state facts are available.</p>}
    <button disabled={!cursor} onClick={()=>setCursor(null)}>First facts</button>{" "}<button disabled={!result.data.page?.next_cursor} onClick={()=>setCursor(result.data!.page!.next_cursor!)}>Next facts</button>
    <details><summary>Raw state facts for this page</summary><pre>{JSON.stringify(result.data.data,null,2)}</pre></details>
  </>}</Status>;
}

export function RunOutcomes({run,view}: {run:Run;view:RecordData}) {
  const [stateOpen,setStateOpen]=useState(false);
  const result=useResource(signal=>api(`/runs/${run.id}/outcomes?${query({view})}`,{signal}),[run.id,view]);
  return <div className="run-results"><p className="scope-note">Full-run outcomes. Time and participant filters do not recompute these results.</p><Status {...result}>{result.data&&<>
    <h2>{result.data.data.title}</h2><p>{result.data.data.description}</p>
    {(result.data.data.sections || []).map((s:RecordData,i:number)=><ReadableSection key={i} section={s}/>)}
    {(result.data.data.tables || []).map((t:RecordData,i:number)=><section key={i}><h3>{t.title}</h3><p>{t.description}</p>
      {t.columns.length>4&&<p className="table-scroll-hint">Scroll horizontally to see all columns.</p>}
      <div className="result-table" tabIndex={0} role="region" aria-label={t.title}><table><thead><tr>{t.columns.map((c:string,j:number)=><th key={j} scope="col">{c}</th>)}</tr></thead><tbody>{t.rows.map((row:string[],j:number)=><tr key={j}>{row.map((v,k)=>k===0?<th key={k} scope="row">{v}</th>:<td key={k}>{v}</td>)}</tr>)}</tbody></table></div>
    </section>)}
    <details><summary>Raw outcome report</summary><pre>{JSON.stringify(result.data.data,null,2)}</pre></details>
  </>}</Status>
    <details className="final-state-details" onToggle={e=>setStateOpen(e.currentTarget.open)}><summary>Final state details</summary>
      <p>Recorded state facts and scenario parameters. These are supporting evidence, not performance scores.</p>
      {stateOpen&&<FinalState run={run} view={view}/>}
    </details>
  </div>;
}
