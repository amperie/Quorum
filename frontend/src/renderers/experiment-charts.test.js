import { expect, it } from "vitest";
import { loadChartRuns } from "./experiment-charts";

it("loads at most three runs at once and publishes before the slowest finishes", async () => {
  const pending = new Map(), received = [];
  let inFlight = 0, peak = 0;
  const load = loadChartRuns([0, 1, 2, 3, 4], id => new Promise(resolve => {
    inFlight++; peak = Math.max(peak, inFlight);
    pending.set(id, () => {inFlight--; resolve(id);});
  }), value => received.push(value), () => true);
  expect(pending.size).toBe(3);
  pending.get(1)(); await Promise.resolve();
  expect(received).toEqual([1]);
  expect(pending.has(3)).toBe(true);
  pending.get(3)(); await Promise.resolve();
  pending.get(4)(); pending.get(2)(); pending.get(0)();
  await load;
  expect(peak).toBe(3);
  expect(received.sort()).toEqual([0, 1, 2, 3, 4]);
});

it("discards stale responses and stops dispatching when selection changes", async () => {
  let active = true;
  const resolve = [], received = [];
  const load = loadChartRuns([0, 1, 2, 3], () => new Promise(done => resolve.push(done)),
    value => received.push(value), () => active);
  active = false;
  resolve.forEach(done => done("old"));
  await load;
  expect(resolve.length).toBe(3);
  expect(received).toEqual([]);
});

it("propagates failures without starting more work or publishing late results", async () => {
  const resolve = [], received = [];
  const load = loadChartRuns([0, 1, 2, 3], id => id === 0 ? Promise.reject(new Error("changed")) : new Promise(done => resolve.push(done)),
    value => received.push(value), () => true);
  await expect(load).rejects.toThrow("changed");
  resolve.forEach(done => done("late"));
  await Promise.resolve();
  expect(resolve.length).toBe(2);
  expect(received).toEqual([]);
});
