import type { RecordData } from "./types";

export function formatNumber(value: unknown): string {
  if (typeof value !== "number") return String(value);
  return (Math.abs(value) < 0.005 ? 0 : value).toLocaleString("en-US", {
    maximumFractionDigits: 2,
  });
}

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
  return `${formatNumber(outcome.value)} ${outcome.units}`;
}
