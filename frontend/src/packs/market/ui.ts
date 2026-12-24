import type { PackRenderers } from "../../presentation/registry";
import { MarketRunSummary } from "./run-summary";
import { ExperimentDiagnostics, MarketDiagnostics } from "./market-diagnostics";

export const renderers: PackRenderers = {
  summaries: {"market-ownership-v1":MarketRunSummary}, // established v1 renderer identity
  runs: {"market.diagnostics":MarketDiagnostics},
  experiments: {"market.diagnostics":ExperimentDiagnostics},
};
