import { describe, expect, test } from "vitest";
import { communicationScope, updateCommunicationScope } from "./communication-scope";

describe("recorded communication navigation",()=>{
  test("retains focus, delivery, round and record for the same run only",()=>{
    const page=updateCommunicationScope({},"r",{flow:"delivery",focus:"agent:B",round:"3",record:"id"});
    expect(communicationScope(page,"r")).toMatchObject({flow:"delivery",focus:"agent:B",round:"3",record:"id"});
    expect(communicationScope(page,"other")).toEqual({});
    expect(communicationScope(updateCommunicationScope(page,"r",{focus:"space:room"}),"r").flow).toBe("delivery");
  });
  test("rejects unsupported filters and oversized references",()=>{
    const scope=communicationScope({communication_scope:{run:"r",flow:"unexpected",round:"-1",record:"x".repeat(301)}},"r");
    expect(scope.flow).toBeUndefined();expect(scope.round).toBe("");expect(scope.record).toBeNull();
  });
});
