import { expect,it } from 'vitest';
import { messageContent,readable } from './event-detail';

it('extracts the delivered projection rather than leaking its original into the message box',()=>{
  const data={information_flow:{original:{payload:{secret:'hidden'}},after:{payload:{text:'visible'}}}};
  expect(messageContent(data,{})).toEqual({text:'visible'});
  expect(messageContent({event:{type:'core.delivered'}},{})).toBeUndefined();
});
it('unwraps stored message records for reading without changing the technical record',()=>{
  const encoded={type:'Message',fields:{text:'<script>not executable</script>',items:{tuple:[{type:'Item',fields:{value:3}}]}}};
  const original=JSON.stringify(encoded);
  expect(readable(encoded)).toEqual({text:'<script>not executable</script>',items:[{value:3}]});
  expect(JSON.stringify(encoded)).toBe(original);
  const data={publication:{type:'core.publish',payload_json:{engine_event:{fields:{payload:{fields:{payload:encoded}}}}}}};
  expect(messageContent(data,{})).toBe(encoded);
});
