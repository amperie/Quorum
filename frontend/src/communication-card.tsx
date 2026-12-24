import { useState } from "react";
import { api, q, query } from "./runtime";
import { Status, useResource } from "./components";
import { communicationScope, updateCommunicationScope } from "./communication-scope";
import { SpaceDescription } from "./space-description-card";
import { ReadableSection } from "./run-outcomes";
import type { RecordData, Run } from "./types";

function RawMessage({row,run,view}: {row:RecordData;run:Run;view:RecordData}) {
  const result=useResource(async signal=>row.payload.content_key?(await api(`/runs/${run.id}/critical-content/${row.payload.content_key}?${query({view})}`,{signal})).data:null,[row,run.id,view]);
  return <Status {...result}><pre role="region" tabIndex={0} aria-label="Exact recorded communication data">{JSON.stringify({metadata:row,content:result.data},null,2)}</pre></Status>;
}

export function CommunicationCard({row,run,view,time}: {row:RecordData;run:Run;view:RecordData;time:string}) {
  const [raw,setRaw]=useState(communicationScope(q.state.page,run.id).record===row.id), p=row.payload;
  const space=(run.config_json?.engine?.information_spaces?.spaces||[]).find((s:RecordData)=>s.space_id===row.space_id);
  const route=(run.config_json?.engine?.information_spaces?.routes||[]).find((r:RecordData)=>r.route_id===p.route_id&&(r.version||1)===(p.route_version||1));
  const destinations=(run.config_json?.engine?.information_spaces?.routes||[]).filter((r:RecordData)=>r.source===row.space_id).map((r:RecordData)=>r.destination);
  const stage=row.kind==="delivery"?(p.delivered===true?"Delivered to recipient":"Delivery incomplete"):p.stage==="projected"?"Routed to space":p.stage==="source"?"Published to source space":"Published to channel";
  return <article className="communication-card evidence-card">
    <h3>{p.presentation?.title || stage}</h3><p><strong>{stage}</strong> · {time}</p>
    <dl className="result-fields"><div><dt>{route?.source&&!p.sender_id&&!p.origin?"Source space":"From"}</dt><dd>{p.origin || p.sender_id || route?.source || (p.stage==="source"&&space?.system_write?"Simulation system":"Author not recorded")}</dd></div>
      <div><dt>{row.kind==="delivery"?"Recipient":"Destination"}</dt><dd>{row.kind==="delivery"?row.actor_id:row.space_id||p.channel||"Unspecified"}</dd></div>
      {p.route_id&&<div><dt>Recorded route</dt><dd>{p.route_id} (version {p.route_version})</dd></div>}
      {p.reason_code&&<div><dt>Delivery reason</dt><dd>{p.reason_code}</dd></div>}
      {row.kind!=="delivery"&&space?.readers?.length>0&&<div><dt>Configured readers (receipt unconfirmed)</dt><dd>{space.readers.join(", ")}</dd></div>}
      {row.kind!=="delivery"&&p.recipient_ids?.length>0&&<div><dt>Addressed to (receipt unconfirmed)</dt><dd>{p.recipient_ids.join(", ")}</dd></div>}
      {p.stage==="source"&&destinations.length>0&&<div><dt>Configured downstream spaces</dt><dd>{[...new Set(destinations)].join(", ")}</dd></div>}
    </dl>
    {row.kind!=="delivery"&&<p className="muted">Publication and routing do not confirm that an agent received this information.</p>}
    {p.presentation&&<><ReadableSection section={{...p.presentation,title:"Content summary",sections:[],items:(p.presentation.items||[]).slice(0,3)}}/>
      {((p.presentation.sections||[]).length>0||(p.presentation.items||[]).length>3)&&<details><summary>More content details</summary><ReadableSection section={{title:"Additional recorded content",sections:p.presentation.sections,items:(p.presentation.items||[]).slice(3)}}/></details>}
    </>}
    {!p.presentation&&<p>No readable content summary is supplied by this scenario pack. The original content is available below.</p>}
    {row.space_id&&<details><summary>Space description &amp; advertised capabilities</summary><SpaceDescription space={space||{space_id:row.space_id}}/></details>}
    <details open={raw} onToggle={e=>{const open=e.currentTarget.open;setRaw(open);const scope=communicationScope(q.state.page,run.id);if(open||scope.record===row.id)q.savePage(updateCommunicationScope(q.state.page,run.id,{record:open?row.id:null}));}}><summary>Raw communication record</summary>{raw&&<RawMessage row={row} run={run} view={view}/>}</details>
  </article>;
}
