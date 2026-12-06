// Coordinates are display-only. Queries and saved selections retain exact timestamps.
export function decisionAxis(recorded, horizon, mode = "steps") {
  const times = (recorded?.steps || []).map(BigInt), end = BigInt(horizon), unit = 1000000n;
  const ordered=times.every((time,i)=>!i||time>times[i-1]);
  const enabled = mode === "steps" && times.length > 0 && ordered;
  function index(time) {
    let low=0, high=times.length;
    while(low<high){const mid=(low+high)>>1;if(times[mid]<=time)low=mid+1;else high=mid;}
    return low-1;
  }
  function position(value) {
    const time=BigInt(value);if(!enabled)return time;
    const i=index(time);if(i<0)return 0n;
    const next=times[i+1] ?? end+1n;
    return BigInt(i+1)*unit+(time-times[i])*unit/(next-times[i]||1n);
  }
  function label(value, seconds) {
    if(!enabled)return seconds(value,horizon);
    const time=BigInt(value),i=index(time);
    return i<0?"Before step 1":`${i===times.length-1&&time>times[i]?"After step":"Step"} ${i+1}`;
  }
  function input(value) {return String(Math.max(0,index(BigInt(value))+1));}
  function boundary(value, upper=false) {
    if(!/^\d+$/.test(String(value)))throw new Error("Decision step must be a whole number.");
    const step=Number(value);
    if(step>times.length)throw new Error(`Choose a decision step from 0 to ${times.length}.`);
    if(upper)return step===times.length?end:(times[step]>0n?times[step]-1n:0n);
    return step===0?0n:times[step-1];
  }
  return {enabled,position,label,input,boundary,groups:recorded?.groups||[],count:times.length,times};
}
