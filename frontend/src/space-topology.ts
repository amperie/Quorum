import type { RecordData } from "./types";

export interface AccessEdge {agent: string; space: string; read: boolean; write: boolean}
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
