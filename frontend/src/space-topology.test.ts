import { expect, it } from "vitest";
import { arrangeTopology, informationFocus, spaceTopology } from "./space-topology";

it("keeps read, write and shared access separate without adding system actors",()=>{
  const graph=spaceTopology({actors:[{actor_id:'a'},{actor_id:'idle'}],engine:{information_spaces:{spaces:[
    {space_id:'shared',readers:['a','b'],writers:['b'],system_write:true},
    {space_id:'private',readers:['a'],writers:[],kind:'private'}]}}});
  expect(graph.edges).toEqual([{agent:'a',space:'shared',read:true,write:false},
    {agent:'b',space:'shared',read:true,write:true},{agent:'a',space:'private',read:true,write:false}]);
  expect(graph.agents.map(a=>a.id)).toEqual(['a','idle','b']);
  expect(spaceTopology({}).spaces).toEqual([]);
});
it("lays out connections deterministically without dropping isolated nodes or mutating input",()=>{
  const agents=['c','b','a'],spaces=['z','y','x'];
  const edges=[{agent:'a',space:'z',read:true,write:false},{agent:'b',space:'x',read:false,write:true}];
  const result=arrangeTopology(agents,spaces,edges);
  expect(result).toEqual(arrangeTopology([...agents].reverse(),[...spaces].reverse(),edges));
  expect(new Set(result.agents)).toEqual(new Set(agents));
  expect(new Set(result.spaces)).toEqual(new Set(spaces));
  expect(agents).toEqual(['c','b','a']);
});

it("highlights recorded transfers without treating readable membership as delivery",()=>{
  const event={type:'core.space_source',information_stage:'published',presentation:{space:'a',participants:['reader']}};
  expect(informationFocus(event).agents).toEqual([]);
  expect(informationFocus(event).system).toBe(false);
  const system=informationFocus(event,{event:{payload_json:{engine_event:{fields:{payload:{fields:{origin:null}}}}}},command:{actor_id:'critical'}});
  expect(system.system).toBe(true);
  expect(system.initiator).toBe('critical');
  expect(system.agents).toEqual(['critical']);
  expect(system.edges).toEqual([]);
  const initial=informationFocus({...event,type:'core.space_projected'},
    {information_flow:{original:{origin:null},after:{space_id:'a'}}});
  expect(initial.system).toBe(true);
  expect(initial.initiator).toBeUndefined();
  expect(informationFocus(event,{event:{payload_json:{engine_event:{fields:{payload:{fields:{origin:'writer'}}}}}}}).edges)
    .toEqual([{agent:'writer',space:'a',read:false,write:true}]);
  const detail={information_flow:{before:{space_id:'a'},after:{space_id:'b'}}};
  const routed=informationFocus({...event,information_stage:'routed'},detail);
  expect(routed.spaces).toEqual(['b','a']);
  expect(routed.source).toBe('a');
  expect(routed.agents).toEqual([]);
  const delivered=informationFocus({...event,information_stage:'delivered'},detail);
  expect(delivered.spaces).toEqual(['b']);
  expect(delivered.edges).toEqual([{agent:'reader',space:'b',read:true,write:false}]);
  expect(informationFocus({...event,information_stage:'issue'},detail).edges).toEqual([]);
});
