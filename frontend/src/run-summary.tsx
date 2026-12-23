import { api, query } from "./runtime";
import { Status, useResource } from "./components";
import type { RecordData, Run } from "./types";
import { MarketRunSummary } from "./packs/market/run-summary";
import { useEffect } from "react";

// Renderer keys are supplied by packs; the shell has no market accounting logic.
const renderers:Partial<Record<string,typeof MarketRunSummary>>={"market-ownership-v1":MarketRunSummary};
export function RunSummary({run,view,descriptors,onUnavailable}:{run:Run;view:RecordData;descriptors?:RecordData|null;onUnavailable?:()=>void}) {
  const result=useResource(async signal=>{
    const [summary,views]=await Promise.all([
      api(`/runs/${run.id}/run-summary?${query({view})}`,{signal}),
      descriptors===undefined ? api(`/runs/${run.id}/views?${query({view})}`,{signal}) : null,
    ]);
    return {summary:summary.data,views:views?.data};
  },[run.id,view]);
  const Renderer=renderers[result.data?.summary?.renderer];
  useEffect(()=>{if(result.data&&!Renderer)onUnavailable?.();},[result.data,Renderer,onUnavailable]);
  const displayViews=descriptors||result.data?.views;
  return <Status {...result}>{Renderer&&result.data&&displayViews?<Renderer run={run} view={view} data={result.data.summary} descriptors={displayViews}/>:null}</Status>;
}
