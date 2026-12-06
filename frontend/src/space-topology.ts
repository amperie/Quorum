import type { RecordData } from "./types";

export interface AccessEdge {agent: string; space: string; read: boolean; write: boolean}

// Event participants on a publication are potential readers, not confirmed recipients.
export function informationFocus(event: RecordData, detail?: RecordData) {
  const flow=detail?.information_flow,space=flow?.after?.space_id||event.presentation?.space;
  const payload=detail?.event?.payload_json?.engine_event?.fields?.payload?.fields||{};
  const source=event.information_stage==='routed'?(flow?.before?.space_id||flow?.route?.source):null;
  const origin=event.type==='core.space_source'?payload.origin:
    event.type==='core.space_projected'?flow?.original?.origin:
    event.type==='core.space_write'&&detail?.command?.kind?(detail.command.kind==='space.write'?detail.command.actor_id:null):undefined;
  const writer=event.information_stage==='published'?origin:null;
  const system=event.information_stage==='published'&&origin===null;
  const initiator=system?detail?.command?.actor_id:null;
  const recipients=event.information_stage==='delivered'?(event.presentation?.participants||[]):[];
  const edges:AccessEdge[]=space?[...recipients.map((id:string)=>({agent:id,space,read:true,write:false})),
    ...(writer?[{agent:writer,space,read:false,write:true}]:[])]:[];
  return {spaces:[...new Set<string>([space,source].filter(Boolean))],agents:[...new Set([...edges.map(e=>e.agent),...(initiator?[initiator]:[])])],edges,system,initiator,
    source:event.information_stage==='routed'&&source!==space?source:null,destination:space,
    label:`${event.presentation?.title||'Information event'} · ${space||'Space not recorded'}`,
    note:event.information_stage==='delivered'?'Arrows show recorded delivery recipients.':
      event.information_stage==='routed'?'Routing between spaces does not establish agent receipt.':
      event.information_stage==='published'?(writer?'Arrow shows the recorded writer.':system?`${initiator?`${initiator} triggered the recorded System publication. `:''}System → space: publication, not agent receipt.`:'Publisher evidence is loading or unavailable; no sender is inferred.'):
      'Delivery was not confirmed; no recipient arrows are inferred.'};
}
export function spaceTopology(config: RecordData) {
  const spaces: RecordData[] = config.engine?.information_spaces?.spaces || [];
  const agents = new Map<string, RecordData>((config.actors || []).map((a: RecordData) => [a.actor_id, {id:a.actor_id,label:a.display_name||a.actor_id,policy:a.policy}]));
  const edges: AccessEdge[] = [];
  for(const space of spaces){const readers=new Set<string>(space.readers),writers=new Set<string>(space.writers);
    for(const id of new Set<string>([...readers,...writers])){
    if(!agents.has(id))agents.set(id,{id,label:id,policy:"Observer / other participant"});
    edges.push({agent:id,space:space.space_id,read:readers.has(id),write:writers.has(id)});
  }}
  return {agents:[...agents.values()],spaces,edges,routes:config.engine?.information_spaces?.routes || []};
}

// Alternating barycentres reduce crossings without a force simulation or layout jitter.
export function arrangeTopology(agentIds: string[], spaceIds: string[], edges: AccessEdge[]) {
  let agents=[...agentIds].sort(),spaces=[...spaceIds].sort();
  const neighbors=new Map<string,string[]>();
  for(const edge of edges){for(const [a,b] of [[`a:${edge.agent}`,`s:${edge.space}`],[`s:${edge.space}`,`a:${edge.agent}`]]){
    if(!neighbors.has(a))neighbors.set(a,[]);neighbors.get(a)!.push(b);
  }}
  const reorder=(ids:string[],prefix:string,opposite:string[],other:string)=>{
    const ranks=new Map(opposite.map((id,i)=>[other+id,i]));
    const score=(id:string)=>{const values=(neighbors.get(prefix+id)||[]).filter(n=>ranks.has(n)).map(n=>ranks.get(n)!);return values.length?values.reduce((a,b)=>a+b,0)/values.length:Infinity;};
    const scores=new Map(ids.map(id=>[id,score(id)]));
    return [...ids].sort((a,b)=>(scores.get(a)!-scores.get(b)!)||a.localeCompare(b));
  };
  for(let i=0;i<4;i++){spaces=reorder(spaces,"s:",agents,"a:");agents=reorder(agents,"a:",spaces,"s:");}
  return {agents,spaces};
}
