import { describe, expect, test } from "vitest";
import { compileResearchView } from "./compile";
import type { ResearchView } from "./generated";
const fixture: ResearchView = {api:"quorum.presentation/2",scenario:"new-scenario",recorded_version:"1",run_id:"r",revision:"8",view:"overview",question:"What happened?",limitations:[],ui:{panel_slots:[],run_extension:null,experiment_extension:null},models:[{id:"m",type:"metric",label:"Outcome",description:"Recorded result",scope:"Run",value:0,reason:null,unit:"items",display_unit:null,display_divisor:1,metric_version:"1",evidence:{kind:"metric",id:"record",label:"Recorded metric"}}],sections:[{id:"section",intent:"show_metric",model_ref:"m",priority:"primary",disclosure:"default"}]};
describe("research view compiler",()=>{
 test("stable validated rendering and zero preservation",()=>{const c=compileResearchView(fixture,"r","8");expect(c?.primary[0].model.value).toBe(0);expect(c).toEqual(compileResearchView(fixture,"r","8"));});
 test("wrong run or stale view rejected",()=>{expect(compileResearchView(fixture,"other","8")).toBeNull();expect(compileResearchView(fixture,"r","9")).toBeNull();});
 test("malformed reference, unknown intent, extra field and invalid numeric result fail closed",()=>{
   for(const altered of [{...fixture, sections:[{...fixture.sections[0],model_ref:"missing"}]},{...fixture,sections:[{...fixture.sections[0],intent:"run_js"}]},{...fixture,script:"alert(1)"},{...fixture,models:[{...fixture.models[0],value:NaN}]},{...fixture,models:[{...fixture.models[0],evidence:null}]}]) expect(compileResearchView(altered,"r","8")).toBeNull();
 });
});
