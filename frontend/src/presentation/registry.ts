import type { ComponentType } from "react";
import type { RecordData, Run } from "../types";

export type SummaryProps = { run: Run; view: RecordData; data: RecordData; descriptors: RecordData };
export type RunExtensionProps = {runId:string;view:RecordData;axis:RecordData|null;horizon:string;axisMode:string};
export type ExperimentExtensionProps = {id:string};
export type PackRenderers = {
  summaries?: Record<string,ComponentType<SummaryProps>>;
  runs?: Record<string,ComponentType<RunExtensionProps>>;
  experiments?: Record<string,ComponentType<ExperimentExtensionProps>>;
};

// Trusted, reviewed build-time modules only: no module path or code from a payload.
const modules=import.meta.glob<{renderers:PackRenderers}>("../packs/*/ui.ts",{eager:true});
function collect<K extends keyof PackRenderers>(kind:K): Map<string, NonNullable<PackRenderers[K]>[string]> {
  const result=new Map<string, NonNullable<PackRenderers[K]>[string]>();
  for(const module of Object.values(modules)) {
    const entries=Object.entries(module.renderers[kind]||{}) as [string,NonNullable<PackRenderers[K]>[string]][];
    for(const [key,renderer] of entries) {
      if(result.has(key)) throw new Error(`Duplicate registered ${kind} renderer: ${key}`);
      result.set(key,renderer);
    }
  }
  return result;
}
export const summaryRenderers=collect("summaries");
export const runRenderers=collect("runs");
export const experimentRenderers=collect("experiments");
