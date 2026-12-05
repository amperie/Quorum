import { expect, it } from "vitest";
import { timelineGroups } from "./timeline-map";

it("bounds dense markers without dropping the events available in each cluster",()=>{
  const events=Array.from({length:50},(_,i)=>({id:String(i),seq:i,sim_time_us:i}));
  const groups=timelineGroups(events,0,49,10);
  expect(groups.length).toBeLessThanOrEqual(10);
  expect(groups.flat().map(e=>e.id)).toEqual(events.map(e=>e.id));
});
it("keeps coincident events and respects exact large timestamp boundaries",()=>{
  const start=9007199254740993n;
  const rows=[-1n,0n,0n,1n,2n].map((offset,seq)=>({seq,sim_time_us:String(start+offset)}));
  expect(timelineGroups(rows,start,start+1n).flat()).toHaveLength(3);
});
it("clusters neighboring events across bucket boundaries to avoid overlapping markers",()=>{
  const rows=[49,50,99,100].map((sim_time_us,seq)=>({sim_time_us,seq}));
  expect(timelineGroups(rows,0,1000,20).map(group=>group.length)).toEqual([4]);
});
