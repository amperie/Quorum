import { api, query } from "./runtime";
import { Status, useResource } from "./components";
import type { RecordData, Run } from "./types";
import { summaryRenderers } from "./presentation/registry";
import { useEffect } from "react";

export function RunSummary({run,view,descriptors,onUnavailable}:{run:Run;view:RecordData;descriptors?:RecordData|null;onUnavailable?:()=>void}) {
  const result=useResource(async signal=>{
    const [summary,views]=await Promise.all([
      api(`/runs/${run.id}/run-summary?${query({view})}`,{signal}),
      descriptors===undefined ? api(`/runs/${run.id}/views?${query({view})}`,{signal}) : null,
    ]);
    return {summary:summary.data,views:views?.data};
  },[run.id,view]);
  const Renderer=summaryRenderers.get(result.data?.summary?.renderer);
  useEffect(()=>{if(result.data&&!Renderer)onUnavailable?.();},[result.data,Renderer,onUnavailable]);
  const displayViews=descriptors||result.data?.views;
  return <Status {...result}>{Renderer&&result.data&&displayViews?<Renderer run={run} view={view} data={result.data.summary} descriptors={displayViews}/>:result.data?.summary?.renderer&&!Renderer?<p role="status">This registered summary is unavailable. Use the recorded evidence and timeline.</p>:null}</Status>;
}
