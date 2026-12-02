import { describe, expect, it } from "vitest";
import { stateChartChoices, stateChartLines } from "./state-charts";

const row = (actor, time, value, perspective = "agent", units = "tokens") => ({actor_id: actor, time_us: String(time), perspective,
  facts: [{key: `${actor}:balance`, chart_key: "pack.balance", label: "Balance", units, number: value}]});

describe("pack-defined state charts", () => {
  it("groups actors without interpreting their IDs or mixing sources/units", () => {
    const choices = stateChartChoices([row("a:one", 0, 10), row("b", 0, 20), row("b", 1, 5, "researcher"), row("b", 1, 5, "agent", "items")], "Resources");
    expect(choices.size).toBe(3);
    expect([...choices.values()][0].label).toBe("Resources · Balance · Agent observations");
  });
  it("retains exact observations, zero values and inclusive time bounds", () => {
    const rows = [row("a", 0, 99), row("a", 1, 0), row("a", 1, 2), row("b", 2, 8), row("b", 3, 3), row("b", 2, 50, "researcher")];
    const choice = [...stateChartChoices(rows).values()][0];
    const lines = stateChartLines(rows, choice, 1n, 2n);
    expect(lines.get("a").map(s => s.fact.number)).toEqual([0, 2]);
    expect(lines.get("b").map(s => s.fact.number)).toEqual([8]);
    expect(lines.get("a")[0].row).toBe(rows[1]);
  });
  it("does not invent chart groupings for packs that do not declare them", () => {
    expect(stateChartChoices([{perspective: "agent", facts: [{key: "a:cash", label: "Cash", number: 3}]}]).size).toBe(0);
  });
});
