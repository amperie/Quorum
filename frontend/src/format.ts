import type { RecordData } from "./types";

export function formatSimTime(value: string | number | bigint, horizon = value): string {
  const time = BigInt(value), span = BigInt(horizon);
  if (span < 1000n) return `${time} µs`;
  if (span < 1000000n) return `${Number(time) / 1000} ms`;
  const scale = span >= 3600000000n ? 3600000000n : span >= 60000000n ? 60000000n : 1000000n;
  const tenths = (time * 10n + scale / 2n) / scale;
  return `${tenths === 0n ? "0" : `${tenths / 10n}.${tenths % 10n}`} ${scale === 3600000000n ? "h" : scale === 60000000n ? "min" : "seconds"}`;
}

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
