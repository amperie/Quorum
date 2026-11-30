import type { RecordData } from "./types";

export function formatOutcome(outcome: RecordData, run: RecordData): string {
  if (outcome.value == null) return "Unavailable";
  const params = run.config_json?.scenario_params || {};
  const instruments = (params.market || params).instruments || [];
  const dollars =
    outcome.units === "USD minor units" ||
    (outcome.units === "currency minor units" &&
      instruments.length > 0 &&
      instruments.every(
        (instrument: RecordData) => (instrument.currency || "USD") === "USD",
      ));
  if (dollars && typeof outcome.value === "number")
    return (outcome.value / 100).toLocaleString("en-US", {
      style: "currency",
      currency: "USD",
    });
  const value =
    typeof outcome.value === "number"
      ? outcome.value.toLocaleString(undefined, { maximumFractionDigits: 6 })
      : String(outcome.value);
  return `${value} ${outcome.units}`;
}
