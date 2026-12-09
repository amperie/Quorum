import { expect, it } from "vitest";
import { decisionAxis, plannedRounds } from "./decision-axis";

it("uses recorded steps rather than manufacturing ticks across gaps",()=>{
  const axis=decisionAxis({steps:[100,110,150],groups:[]},300);
  expect([100,110,150].map(axis.position)).toEqual([1000000n,2000000n,3000000n]);
  expect(axis.position(130)).toBe(2500000n);
  expect(axis.label(99)).toBe("Before round 1");
  expect(axis.label(300)).toBe("End of round 3");
  expect(axis.boundary("2")).toBe(110n);
  expect(axis.boundary("2",true)).toBe(149n);
  expect(()=>axis.boundary("1.5")).toThrow("whole number");
  expect(()=>axis.boundary("4")).toThrow("0 to 3");
});
it("keeps exact large integer timestamps and handles a single decision",()=>{
  const base=9007199254740993n,axis=decisionAxis({steps:[String(base)]},String(base+10n));
  expect(axis.position(base)).toBe(1000000n);
  expect(axis.boundary("1")).toBe(base);
  expect(axis.input(base+2n)).toBe("1");
  expect(decisionAxis({steps:[0]},0).boundary("0",true)).toBe(0n);
});
it("falls back to time when no decisions exist and honors the time toggle",()=>{
  for(const axis of [decisionAxis(null,300),decisionAxis({steps:[0,10]},300,"time"),decisionAxis({steps:[10,10]},300)]){
    expect(axis.enabled).toBe(false);
    expect(axis.position(123)).toBe(123n);
    expect(axis.label(123,(v)=>`${v} µs`)).toBe("123 µs");
  }
});

it("counts planned rounds independently of recorded completion",()=>{
  expect(plannedRounds({engine:{start_time_us:500,end_time_us:1501,decision_interval_us:100}})).toBe("11");
  expect(plannedRounds({engine:{end_time_us:100000000,decision_interval_us:1000000}})).toBe("100");
  expect(plannedRounds({engine:{end_time_us:0,decision_interval_us:1}})).toBe("0");
  expect(plannedRounds({})).toBe(null);
  expect(plannedRounds({engine:{end_time_us:100,decision_interval_us:0}})).toBe(null);
});
