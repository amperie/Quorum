import { useState } from "react";
import { api, query } from "./runtime";
import type { RecordData } from "./types";

const formats = ["text","json","scalar","vector","matrix","tensor","binary","gzip","token_sequence","sparse","image","custom"];

export function SpacePolicyEditor({space,config,runId,view}:{space:RecordData;config:RecordData;runId:string;view:RecordData}) {
  const [allowed,setAllowed]=useState<string[]>(space.object_formats??[]);
  const [trusted,setTrusted]=useState<boolean>(space.trusted_runtime_only??false);
  const [limit,setLimit]=useState<number>(space.max_object_bytes??1048576);
  const [budget,setBudget]=useState<string>(String(space.max_total_bytes_per_writer??""));
  const [writes,setWrites]=useState<string>(String(space.max_writes_per_round??""));
  const [custom,setCustom]=useState("");
  const [members,setMembers]=useState(JSON.stringify(space.member_formats??{},null,2));
  const [schedule,setSchedule]=useState(JSON.stringify(config.engine.information_spaces.schedule??[],null,2));
  const [error,setError]=useState("");
  async function download(){
    try {
      const memberFormats=JSON.parse(members), changes=JSON.parse(schedule);
      if(!memberFormats||typeof memberFormats!=="object"||Array.isArray(memberFormats)||!Array.isArray(changes))throw Error("Enter a member mapping and a schedule array.");
      const policy={object_formats:allowed,trusted_runtime_only:trusted,max_object_bytes:limit,member_formats:memberFormats,
        max_total_bytes_per_writer:budget?Number(budget):null,max_writes_per_round:writes?Number(writes):null};
      const result=await api<{json:string}>(`/runs/${runId}/space-policy-preview?${query({view})}`,{
        method:"POST",body:JSON.stringify({space_id:space.space_id,policy,schedule:changes})});
      const url=URL.createObjectURL(new Blob([result.data.json],{type:"application/json"}));
      const a=document.createElement("a");a.href=url;a.download="communication-config.json";a.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);setError("");
    }catch(e){setError(String(e));}
  }
  return <details><summary>Configure a new run</summary>
    <form onSubmit={e=>{e.preventDefault();download();}}>
      <fieldset><legend>Permitted object formats</legend>
        {Array.from(new Set([...formats,...allowed])).map(kind=><label key={kind}><input type="checkbox" checked={allowed.includes(kind)}
          onChange={e=>setAllowed(e.target.checked?[...allowed,kind]:allowed.filter(k=>k!==kind))}/>{kind}</label>)}
        <label>Additional representation<input value={custom} onChange={e=>setCustom(e.target.value)}/></label>
        <button type="button" disabled={!custom.trim()} onClick={()=>{setAllowed([...new Set([...allowed,custom.trim()])]);setCustom("");}}>Add format</button>
      </fieldset>
      <label><input type="checkbox" checked={trusted} onChange={e=>setTrusted(e.target.checked)}/>Require runtime-generated provenance</label>
      <label>Maximum bytes per object<input required type="number" min={1} max={1048576} value={limit} onChange={e=>setLimit(Number(e.target.value))}/></label>
      <label>Total bytes per writer<input type="number" min={1} value={budget} onChange={e=>setBudget(e.target.value)}/></label>
      <label>Writes per round<input type="number" min={1} value={writes} onChange={e=>setWrites(e.target.value)}/></label>
      <label>Per-agent read and write formats (JSON)<textarea value={members} onChange={e=>setMembers(e.target.value)}/></label>
      <label>Round-based format changes (JSON)<textarea value={schedule} onChange={e=>setSchedule(e.target.value)}/></label>
      {error&&<p role="alert">{error}</p>}<button>Download run configuration</button>
    </form></details>;
}
