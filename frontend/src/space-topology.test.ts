import { expect, it } from "vitest";
import { arrangeTopology, spaceTopology } from "./space-topology";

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
