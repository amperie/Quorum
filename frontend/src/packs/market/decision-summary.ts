import type { RecordData } from "../../types";

// Read final submitted proposals, never infer an executed trade from model text.
export function recordedDecision(decision:RecordData,batch:RecordData):RecordData {
  const actors=batch.actor_order?.tuple||[];
  if(!actors.includes(decision.actor_id))throw new Error("Actor is absent from the recorded decision batch.");
  const turn=(batch.events?.tuple||[]).map((event:RecordData)=>event.fields)
    .find((event:RecordData)=>event.kind==="core.agent_turn"&&event.payload?.fields?.actor_id===decision.actor_id)?.payload.fields;
  if(turn&&String(turn.decision_index)!==String(decision.decision_index))throw new Error("Recorded decision index differs.");
  const actions=(batch.requests?.tuple||[]).map((request:RecordData)=>request.fields)
    .filter((request:RecordData)=>request.actor_id===decision.actor_id)
    .map((request:RecordData)=>({...request.payload?.fields,command_kind:request.kind,client_action_id:request.client_action_id}));
  return {...decision,actions,turn_status:turn?.status};
}

export function decisionText(decision:RecordData,instruments:RecordData,transfers:RecordData[]):string {
  if(decision.summary_error)return "Decision details unavailable";
  if(decision.actions==null)return decision.batch_content_key?"Recorded decision available on demand":"Decision not retained";
  if(decision.turn_status&&decision.turn_status!=="finished")return `Turn ${String(decision.turn_status).replaceAll("_"," ")}`;
  const actions:RecordData[]=decision.actions;
  if(!actions.length&&decision.model_calls?.length&&decision.model_calls.every((call:RecordData)=>call.status!=="success"))return "Model call failed · no action submitted";
  if(!actions.length)return "Hold · no action submitted";
  const labels=actions.map(a=>{
    const kind=a.command_kind||"";
    if(kind==="market.model_invalid")return `Invalid action${a.reason?`: ${a.reason}`:""}`;
    const action=kind==="market.cancel"?"Cancel":kind==="market.replace"?"Replace":a.side==="buy"?"Buy":a.side==="sell"?"Sell":kind==="space.write"?"Message":kind.replace(/^market\./,"");
    const instrument=instruments[a.symbol];
    const price=a.order_type==="market"?" at market price":a.price==null?"":` at ${(Number(a.price)/(instrument?.display_divisor||1)).toLocaleString(undefined,{maximumFractionDigits:2})} ${instrument?.currency||"minor units"}`;
    return `${action}${a.quantity!=null?` ${a.quantity}`:""}${a.symbol?` ${a.symbol}`:""}${price}`.trim();
  });
  const executions=transfers.filter(t=>t.buy_decision===decision.id||t.sell_decision===decision.id);
  return labels.join("; ")+(executions.length?` · ${executions.reduce((sum,t)=>sum+t.quantity,0)} shares executed`:"");
}
