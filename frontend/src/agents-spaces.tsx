import { useCallback, useId, useMemo, useRef, useState } from "react";
import type { RecordData, Run } from "./types";
import { arrangeTopology, informationFocus, spaceTopology } from "./space-topology";
import "./agents-spaces.css";
import { SpaceMessages } from "./space-messages";
import { CriticalSpaceFlow } from "./critical-space-flow";
import { SpacePolicyEditor } from "./space-policy-editor";
import { SpaceDescription } from './space-description-card';
import { q } from "./runtime";
import { communicationScope, updateCommunicationScope } from "./communication-scope";
import { spaceDescriptionLines } from './space-description.js';

export function AgentsSpaces({run,view,axis,showMessages=true}: {run:Run;view:RecordData;axis:RecordData|null;showMessages?:boolean}) {
  const topology=useMemo(()=>spaceTopology(run.config_json||{}),[run.config_json]);
  const saved=communicationScope(q.state.page,run.id);
  const [selected,setSelected]=useState<string>(()=> {
    const focus=saved.focus||"";
    return topology.agents.some(a=>`agent:${a.id}`===focus)||topology.spaces.some(s=>`space:${s.space_id}`===focus)?focus:"";
  }),[search,setSearch]=useState("");
  const [trace,setTrace]=useState(saved.trace===true);
  const critical=run.analysis_coverage?.critical==="available", materialized=!run.analysis_coverage||run.analysis_coverage.history==="materialized";
  const [eventSelection,setEventSelection]=useState<RecordData|null>(null);
  const suppressedEvent=useRef('');
  const showEvent=useCallback((value:RecordData|null)=>{
    if(!value)suppressedEvent.current='';
    if(!value||value.event.id!==suppressedEvent.current)setEventSelection(value);
  },[]);
  const clearEvent=()=>{suppressedEvent.current=eventSelection?.event.id||'';setEventSelection(null);};
  const focus=eventSelection?informationFocus(eventSelection.event,eventSelection.detail):null;
  const eventAgents=new Set(focus?.agents),eventSpaces=new Set(focus?.spaces);
  const select=(value:string)=>{clearEvent();setSelected(value);q.savePage(updateCommunicationScope(q.state.page,run.id,{focus:value,record:null}));};
  const arrow=useId().replaceAll(":","");
  const {agents,spaces,edges,routes}=topology;
  const space=spaces.find(s=>`space:${s.space_id}`===selected),agent=agents.find(a=>`agent:${a.id}`===selected);
  const relatedSpaces=new Set(agent?edges.filter(e=>e.agent===agent.id).map(e=>e.space):space?[space.space_id]:[]);
  const relatedAgents=new Set(edges.filter(e=>relatedSpaces.has(e.space)).map(e=>e.agent));
  const term=search.trim().toLowerCase();
  const searchAgents=new Set(agents.filter(a=>`${a.label} ${a.id}`.toLowerCase().includes(term)).map(a=>a.id));
  const searchSpaces=new Set(spaces.filter(s=>`${s.space_id} ${spaceDescriptionLines(s).join(' ')}`.toLowerCase().includes(term)).map(s=>s.space_id));
  const matchingEdges=edges.filter(e=>searchAgents.has(e.agent)||searchSpaces.has(e.space));
  const neighborAgents=new Set(matchingEdges.map(e=>e.agent)),neighborSpaces=new Set(matchingEdges.map(e=>e.space));
  const spaceMatches=spaces.filter(s=>!term||eventSpaces.has(s.space_id)||searchSpaces.has(s.space_id)||neighborSpaces.has(s.space_id)||relatedSpaces.has(s.space_id));
  const agentMatches=agents.filter(a=>!term||eventAgents.has(a.id)||searchAgents.has(a.id)||neighborAgents.has(a.id)||relatedAgents.has(a.id)||a===agent);
  const visibleAgents=agentMatches.sort((a,b)=>Number(eventAgents.has(b.id))*4+Number(b===agent)*2+Number(relatedAgents.has(b.id))-Number(eventAgents.has(a.id))*4-Number(a===agent)*2-Number(relatedAgents.has(a.id))).slice(0,40);
  const visibleSpaces=spaceMatches.sort((a,b)=>Number(eventSpaces.has(b.space_id))*2+Number(relatedSpaces.has(b.space_id))-Number(eventSpaces.has(a.space_id))*2-Number(relatedSpaces.has(a.space_id))).slice(0,40);
  const aIds=new Set(visibleAgents.map(a=>a.id)),sIds=new Set(visibleSpaces.map(s=>s.space_id));
  const shownEdges=edges.filter(e=>aIds.has(e.agent)&&sIds.has(e.space));
  const layout=arrangeTopology([...aIds],[...sIds],shownEdges);
  const drawnEdges=(focus?focus.edges.filter(e=>aIds.has(e.agent)&&sIds.has(e.space)):shownEdges.filter(e=>agent?e.agent===agent.id:!space||e.space===space.space_id)).slice(0,200);
  const ay=new Map(layout.agents.map((id,i)=>[id,60+i*90])),sy=new Map(layout.spaces.map((id,i)=>[id,60+i*90]));
  const systemY=60+ay.size*90;
  const height=Math.max(190,Math.max(ay.size+Number(Boolean(focus?.system)),sy.size)*90+50);
  const active=(kind:string,id:string)=>focus?(kind==='agent'?eventAgents.has(id):eventSpaces.has(id)):!selected||(kind==="agent"?(agent?id===agent.id:relatedAgents.has(id)):relatedSpaces.has(id));
  const node=(kind:string,id:string,label:string,sub:string,x:number,y:number)=> <g key={`${kind}:${id}`} role="button" tabIndex={0}
    aria-label={`${kind==='agent'?'Agent':'Space'} ${id}`} aria-pressed={selected===`${kind}:${id}`} className={active(kind,id)?"topology-node":"topology-node dim"}
    onClick={()=>select(`${kind}:${id}`)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(`${kind}:${id}`);}}}>
    <title>{label} · {id} · {sub}{kind==='space'?` · ${spaceDescriptionLines(spaces.find(s=>s.space_id===id)||{}).join(' · ')}`:''}</title><rect x={x} y={y-27} width={250} height={58} rx={9}/>
    <text x={x+12} y={y-4}>{label.length>27?`${label.slice(0,24)}…`:label}</text><text className="node-note" x={x+12} y={y+16}>{sub.length>34?`${sub.slice(0,31)}…`:sub}</text>
  </g>;
  return <section className="agents-spaces" aria-label="Agents and information spaces">
    <h2>Agents &amp; spaces</h2>
    <p>Inspect recorded messages and updates. Filter by author or recipient, or by the space where activity was recorded. Configured access is separate from actual communication.</p>
    <div className="topology-and-flow"><div>
    <div className="activity-controls">
      <label>Filter activity by agent or space<select aria-label="Filter activity by agent or space (Focus connection)" value={selected} onChange={e=>select(e.target.value)}><option value="">All agents and spaces</option>
        <optgroup label="Agents">{agents.map(a=><option key={a.id} value={`agent:${a.id}`}>{a.label} ({a.id})</option>)}</optgroup>
        <optgroup label="Spaces">{spaces.map(s=><option key={s.space_id} value={`space:${s.space_id}`}>{s.space_id}</option>)}</optgroup>
      </select></label><button onClick={()=>{select("");setSearch("");}}>Clear activity filter</button>
    </div>
    <p>This is configuration, not evidence of messages sent or received.</p>
    <label>Find configured agent or space<input value={search} onChange={e=>setSearch(e.target.value)}/></label>
    <p>{agents.length} agents · {spaces.length} spaces · {edges.length} access connections · {routes.length} configured routes.</p>
    {focus&&<div className="event-graph-focus" role="status"><strong>Selected event: {focus.label}</strong><p>{focus.note}</p><button onClick={clearEvent}>Clear event highlight</button></div>}
    {!spaces.length?<p>No named information spaces were recorded. This run may use legacy delivery channels; their topology is not inferred.</p>:<>
      <details><summary>How to read this graph</summary><p>{focus?'Green arrows show delivery, blue arrows show publication, and purple arrows show movement between spaces. A dashed link to System shows the action that triggered publication.':'Blue: can read from this space. Orange: can write to it. Purple: both. These connections show access; select an event to see an actual exchange.'}</p><p>System means the simulation published the message. It is not another agent. The graph shows at most 40 nodes per column and 200 connections; search or select a node to narrow a large graph.</p></details>
      <div className="topology-scroll" role="region" tabIndex={0} aria-label="Access graph; scroll to explore">
        <svg viewBox={`0 0 850 ${height}`} width={850} height={height} aria-label={focus?'Selected information event':'Configured information access'} role="group">
          <defs><marker id={arrow} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="context-stroke"/></marker></defs>
          <text x={20} y={20}>Agents</text><text x={570} y={20}>Information spaces</text>
          {drawnEdges.map(e=><path key={`${e.agent}:${e.space}`} className="access-edge" d={`M270 ${ay.get(e.agent)} C390 ${ay.get(e.agent)},450 ${sy.get(e.space)},570 ${sy.get(e.space)}`}
            stroke={focus?(e.read?'#17633c':'#194d90'):e.read&&e.write?'#7253a1':e.write?'#a35e16':'#245ca6'} fill="none" strokeWidth={focus?3:2}
            markerStart={e.read?`url(#${arrow})`:undefined} markerEnd={e.write?`url(#${arrow})`:undefined}>
            <title>{e.agent} · {focus?(e.read?'received':'published'):e.read&&e.write?'reads and writes':e.read?'reads':'writes'} · {e.space}</title></path>)}
          {focus?.source&&sy.has(focus.source)&&sy.has(focus.destination)&&<path className="event-route" d={`M820 ${sy.get(focus.source)} C845 ${sy.get(focus.source)},845 ${sy.get(focus.destination)},820 ${sy.get(focus.destination)}`} fill="none" stroke="#66348b" strokeWidth={3} markerEnd={`url(#${arrow})`}><title>{focus.source} → {focus.destination} · recorded route</title></path>}
          {focus?.system&&sy.has(focus.destination)&&<><path className="system-publication-edge" d={`M270 ${systemY} C390 ${systemY},450 ${sy.get(focus.destination)},570 ${sy.get(focus.destination)}`} fill="none" stroke="#194d90" strokeWidth={3} markerEnd={`url(#${arrow})`}><title>System → {focus.destination} · published</title></path>
            {focus.initiator&&ay.has(focus.initiator)&&<path className="system-trigger-edge" d={`M270 ${ay.get(focus.initiator)} C330 ${ay.get(focus.initiator)},330 ${systemY},270 ${systemY}`} fill="none" stroke="#526174" strokeWidth={2} strokeDasharray="6 4" markerEnd={`url(#${arrow})`}><title>{focus.initiator} → System · recorded triggering action</title></path>}
            <g role="img" aria-label="System publication source" className="topology-node"><rect x={20} y={systemY-27} width={250} height={58} rx={9}/><text x={32} y={systemY-4}>System</text><text className="node-note" x={32} y={systemY+16}>Simulation source · not an agent</text></g></>}
          {visibleAgents.map(a=>node('agent',a.id,a.label,a.policy||'Policy not recorded',20,ay.get(a.id)!))}
          {visibleSpaces.map(s=>node('space',s.space_id,s.space_id,`${s.kind} · ${s.readers.length} readers · ${s.system_write?'system writes':`${s.writers.length} writers`}`,570,sy.get(s.space_id)!))}
        </svg>
      </div>
      <p className="muted">Showing {visibleAgents.length}/{agents.length} agents and {visibleSpaces.length}/{spaces.length} spaces{focus?.system?' + System':''}. {focus?`${drawnEdges.length+Number(focus.system)+Number(Boolean(focus.initiator))+Number(Boolean(focus.source))} recorded links for this event`:`${drawnEdges.length} configured access links shown; these are permissions, not observed exchanges`}.</p>
      <p>Descriptions and advertised capabilities are scenario-author or publisher statements. Configured access and route transformations are shown separately.</p>
    </>}
    <section className="topology-detail" aria-live="polite"><h3>{space?`Space: ${space.space_id}`:agent?`Agent: ${agent.label}`:'Select a node to inspect access and overlaps'}</h3>
      {space&&<><SpaceDescription space={space}/>{run.config_json&&<SpacePolicyEditor key={space.space_id} space={space} config={run.config_json} runId={run.id} view={view}/>}<p>{space.kind} · System writes: {space.system_write?'allowed':'not allowed'}</p><p>Readers: {space.readers.join(', ')||'None'}</p><p>Writers: {space.writers.join(', ')||'None'}</p></>}
      {agent&&<><p>Spaces: {[...relatedSpaces].join(', ')||'None'}</p><p>Other agents connected through these spaces: {[...relatedAgents].filter(id=>id!==agent.id).join(', ')||'None'}</p></>}
      {(agent||space)&&<div className="table-wrap"><table><thead><tr><th>Agent</th><th>Space</th><th>Read</th><th>Write</th></tr></thead><tbody>
        {edges.filter(e=>relatedSpaces.has(e.space)).slice(0,200).map(e=><tr key={`${e.agent}:${e.space}`}><td>{e.agent}</td><td><button onClick={()=>select(`space:${e.space}`)}>{e.space}</button></td><td>{e.read?'Yes':'No'}</td><td>{e.write?'Yes':'No'}</td></tr>)}
      </tbody></table><p>First 200 related access connections. Focus a space to narrow the selection.</p></div>}
    </section>
    {routes.length>0&&<details><summary>Configured space-to-space routes ({routes.length})</summary><p>Routes may transform or delay information. They do not grant membership or establish receipt.</p>
      {routes.filter((r:RecordData)=>!selected||relatedSpaces.has(r.source)||relatedSpaces.has(r.destination)).slice(0,100).map((r:RecordData)=><div key={r.route_id}><p><strong>{r.source} → {r.destination}</strong> · {r.route_id} · kinds: {r.kinds?.join(', ')||'all'} · {(r.transforms||[]).map((t:RecordData)=>t.kind==='delay'?`${t.delay_us} µs delay`:t.kind==='redact'?`Removed fields: ${(t.fields||[]).join(', ')||'none'}`:'Unchanged contents').join('; ')||'No transforms'}</p>{[r.source,r.destination].map(id=><SpaceDescription key={id} space={spaces.find(s=>s.space_id===id)||{space_id:id}}/>)}</div>)}<small>Up to 100 routes for the current focus.</small></details>}
    </div>{showMessages&&<div>
      {critical&&materialized&&<button aria-pressed={trace} onClick={()=>{clearEvent();setTrace(!trace);q.savePage(updateCommunicationScope(q.state.page,run.id,{trace:!trace}));}}>
        {trace?"Back to messages & deliveries":"Trace recorded event paths"}
      </button>}
      {critical&&(!trace||!materialized)
        ? <CriticalSpaceFlow key={run.id} run={{...run,decision_axis:axis}} view={view} space={space?.space_id} participant={agent?.id}/>
        : materialized?<SpaceMessages run={run} view={view} axis={axis} space={space?.space_id} participant={agent?.id} onEvent={showEvent}/>
        : <p>Recorded event paths require materialized history.</p>}
    </div>}</div>
  </section>;
}
