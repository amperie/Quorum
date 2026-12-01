import type { RecordData } from "./types";

export function formatNumber(value: unknown): string {
  if (typeof value !== "number") return String(value);
  return (Math.abs(value) < 0.005 ? 0 : value).toLocaleString("en-US", {
    maximumFractionDigits: 2,
  });
}

export function formatOutcome(outcome: RecordData, _run?: RecordData): string {
  if (outcome.value == null) return "Unavailable";
  const divisor = outcome.display_divisor ?? 1;
  const value = typeof outcome.value === "number" ? outcome.value / divisor : outcome.value;
  const units = outcome.display_units ?? outcome.units;
  if (units === "USD" && typeof value === "number")
    return value.toLocaleString("en-US", { style: "currency", currency: "USD" });
  return `${formatNumber(value)} ${units}`;
}
