import type { PageState, RecordData } from "./types";

const types = ["agents", "updates", "delivery", "all"];
export function communicationScope(page: PageState, run: string): RecordData {
  const state=page.communication_scope;
  if(!state||state.run!==run)return {};
  return {
    focus: typeof state.focus==="string"&&state.focus.length<=300?state.focus:"",
    flow: types.includes(state.flow)?state.flow:undefined,
    round: typeof state.round==="string"&&/^\d{1,9}$/.test(state.round)?state.round:"",
    record: typeof state.record==="string"&&state.record.length<=300?state.record:null,
    trace: state.trace===true,
  };
}
export function updateCommunicationScope(page: PageState, run: string, change: RecordData) {
  return {communication_scope:{run,...communicationScope(page,run),...change}};
}
