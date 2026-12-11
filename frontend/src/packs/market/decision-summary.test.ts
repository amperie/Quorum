import { describe, expect, it } from "vitest";
import { decisionText, recordedDecision } from "./decision-summary";

describe("recorded decision summaries",()=>{
  const instruments={ACME:{currency:"USD",display_divisor:100}};
  it("separates submitted orders from actual linked executions",()=>{
    const decision={id:"A:1",actions:[{command_kind:"market.submit",side:"buy",symbol:"ACME",quantity:5,price:10000}]};
    expect(decisionText(decision,instruments,[])).toBe("Buy 5 ACME at 100 USD");
    expect(decisionText({actions:[{...decision.actions[0],order_type:"market",price:0}]},instruments,[])).toBe("Buy 5 ACME at market price");
    expect(decisionText(decision,instruments,[{buy_decision:"A:1",quantity:2}])).toBe("Buy 5 ACME at 100 USD · 2 shares executed");
    expect(decisionText({actions:[]},instruments,[])).toBe("Hold · no action submitted");
    expect(decisionText({actions:[],turn_status:"timeout"},instruments,[])).toBe("Turn timeout");
    expect(decisionText({actions:[],model_calls:[{status:"provider_error"}]},instruments,[])).toBe("Model call failed · no action submitted");
    expect(decisionText({actions:null},instruments,[])).toBe("Decision not retained");
  });
  it("reads the selected actor's submitted proposals from legacy batch evidence",()=>{
    const batch={actor_order:{tuple:["A","B"]},requests:{tuple:[{fields:{actor_id:"A",kind:"market.submit",payload:{fields:{side:"sell",quantity:2,symbol:"ACME"}}}}]},events:{tuple:[]}};
    expect(recordedDecision({actor_id:"A",decision_index:0},batch).actions[0].side).toBe("sell");
    expect(recordedDecision({actor_id:"B",decision_index:0},batch).actions).toEqual([]);
    expect(()=>recordedDecision({actor_id:"C"},batch)).toThrow("Actor is absent");
    const withTurn={...batch,events:{tuple:[{fields:{kind:"core.agent_turn",payload:{fields:{actor_id:"A",decision_index:"0",status:"finished"}}}}]}};
    expect(recordedDecision({actor_id:"A",decision_index:0},withTurn).turn_status).toBe("finished");
    expect(()=>recordedDecision({actor_id:"A",decision_index:1},withTurn)).toThrow("index differs");
  });
});
