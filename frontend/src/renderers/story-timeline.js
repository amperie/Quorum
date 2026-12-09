"use strict";
import { decisionAxis } from "../decision-axis";
export default function register(q, panels) {
  const {node, api, query, failure, limit} = q;
  const color = type => type.startsWith("core.") ? "#087f77" : "#64798a";
  const action = (text, fn) => {const b = node("button", text); b.type = "button"; b.onclick = () => Promise.resolve().then(fn).catch(failure); return b;};
  const svgNode = (tag, attributes = {}) => {const el = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const [k,v] of Object.entries(attributes)) el.setAttribute(k,String(v)); return el;};
  panels.mountStoryTimeline = async (root, selected, view, current, conditions, eventLabels = {}) => {
    const kinds = {...q.eventLabels, ...eventLabels};
    root.replaceChildren(node("p", "Loading recorded timeline…", "muted"));
    const labels = new Map(conditions.filter(c => c.run_id).map(c => [c.run_id,c.label]));
    const runs = [...selected];
    for (const id of Object.keys(view.runs)) if (!runs.some(r => r.id === id)) {
      const run = (await api(`/runs/${id}?${query({view})}`)).data;
      if (!current()) return;
      runs.push(run); labels.set(id, "Ancestor · " + (run.name || id.slice(0,8)));
    }
    const edges = [];
    for (const run of runs) {
      const response = await api(`/runs/${run.id}/lineage?${query({view, depth:1, limit:1})}`);
      if (!current()) return;
      for (const edge of response.data) {
        const checkpoints = await api(`/runs/${edge.parent_run_id}/checkpoints?${query({view, filters:{id:edge.checkpoint_id}, limit:1})}`);
        if (!current()) return;
        edges.push({...edge, checkpoint: checkpoints.data[0] || null});
      }
    }
    let start = 0n, end = runs.reduce((a,r) => BigInt(r.horizon) > a ? BigInt(r.horizon) : a, 1n), generation = 0, pick = 0;
    const horizon=end;
    const descriptors=await Promise.all(runs.map(run=>api(`/runs/${run.id}/views?${query({view})}`)));
    if(!current())return;
    const recorded=descriptors.map(d=>d.data.decision_axis),common=recorded.every(d=>JSON.stringify(d?.steps)===JSON.stringify(recorded[0]?.steps));
    const axisChoice=node("select");axisChoice.append(new Option("Rounds","steps"),new Option("Simulation time","time"));axisChoice.setAttribute("aria-label","Experiment timeline axis");
    let roundAxis=decisionAxis(common?recorded[0]:null,horizon);
    const formatTime=value=>roundAxis.label(value,q.seconds),timeValue=value=>roundAxis.enabled?roundAxis.input(value):q.timeValue(value);
    const timeMicros=(value,upper=false)=>roundAxis.enabled?roundAxis.boundary(value,upper):q.timeMicros(value);

    const controls = node("div", undefined, "timeline-filters"), startInput = node("input"), endInput = node("input"), filter = node("select"), chart = node("div", undefined, "story-timeline-chart"), lists = node("div"), detail = node("section", undefined, "story-card");
    for (const [name,input,value] of [[`Timeline start (${roundAxis.enabled?"round":"seconds"})`,startInput,start],[`Timeline end (${roundAxis.enabled?"round":"seconds"})`,endInput,end]]) {input.value=timeValue(value);input.inputMode="decimal";input.setAttribute("aria-label",name);const label=node("label",name);label.append(input);controls.append(label);}
    controls.prepend(axisChoice);
    const axisNote=node("p","","muted");
    const describeAxis=()=>{axisNote.textContent=roundAxis.enabled?"Recorded decision rounds; task-specific rounds remain in event details.":axisChoice.value==="steps"?"No common unambiguous round boundaries; showing simulation time.":"Simulation time selected.";};
    describeAxis();controls.append(axisNote);
    axisChoice.onchange=()=>{roundAxis=decisionAxis(common?recorded[0]:null,horizon,axisChoice.value);
      for(const [input,name,value] of [[startInput,"Timeline start",start],[endInput,"Timeline end",end]]){input.value=timeValue(value);const label=`${name} (${roundAxis.enabled?"round":"seconds"})`;input.setAttribute("aria-label",label);input.parentElement.firstChild.textContent=label;}
      describeAxis();draw();};
    filter.setAttribute("aria-label", "Timeline event category");
    for (const [type,label] of [["","All recorded events"],...Object.entries(kinds)]) {const option=node("option",label);option.value=type;filter.append(option);}
    controls.append(filter, action("Apply timeline window", () => refresh()), action("Full run", () => {startInput.value="0";endInput.value=timeValue(horizon);return refresh();}));
    const routine = node("input"), routineLabel = node("label", "Show routine events");
    routine.type = "checkbox"; routine.setAttribute("aria-label", "Show routine events");
    routineLabel.append(routine); controls.append(routineLabel);
    routine.onchange = () => refresh().catch(failure);
    detail.append(node("p", "Select a marker or a listed event to inspect its recorded evidence.", "muted"));
    const lanes = runs.map(run => ({run, events:[], bins:[], total:null, cursor:null, loaded:false, panel:node("details")}));
    root.replaceChildren(node("h3", "Experiment evolution"), node("p", "Lanes share simulation time, not wall-clock time. Separate conditions are not branches. One lane per run. Bars summarize all matching activity in the selected window; select a bar to zoom. Dots show loaded event details.", "muted"), controls, chart, detail, lists);
    root.append(node("p", edges.length ? `${edges.length} recorded parent/child connection(s). Dashed lines mark checkpoint boundaries; they do not imply that execution can resume.` : "No recorded branches in this view. Conditions are independent paired runs.", "muted"));
    if (edges.some(edge=>!edge.checkpoint)) root.append(node("p","Some branch timestamps are unavailable; those connections are not drawn.","missing"));
    for (const lane of lanes) lists.append(lane.panel);
    async function choose(lane, event) {
      const chosen = ++pick;
      const response = await api(`/runs/${event.source_run_id}/events/${event.id}?${query({view})}`);
      if (!current() || chosen !== pick) return;
      detail.replaceChildren(node("h3", kinds[event.type] || "Recorded event"), node("p", `${labels.get(lane.run.id) || lane.run.arm} · ${formatTime(event.sim_time_us)} · phase ${event.phase} · commit ${event.commit_seq}${event.inherited ? " · inherited from parent" : ""}`), node("p", "This is recorded sequence and outcome evidence. It does not infer the agent’s intent or causation.", "muted"), q.eventSummary(response.data, horizon), action("Inspect state / agent view at this event", async () => {
        if (!current()) return;
        await q.openRun(lane.run.id, view, event);
        if (current()) document.getElementById("detail").scrollIntoView({behavior:"smooth"});
      }));
    }
    function draw() {
      const height = 65 + lanes.length * 65, svg = svgNode("svg", {viewBox:`0 0 1000 ${height}`, role:"group", "aria-label":"Recorded experiment event lanes"});
      const x = time => 220 + Number((roundAxis.position(time) - roundAxis.position(start)) * 740000n / (roundAxis.position(end)-roundAxis.position(start) || 1n)) / 1000;
      const inWindow = time => BigInt(time) >= start && BigInt(time) <= end;
      const axis = svgNode("text", {x:220,y:20});axis.textContent=formatTime(start);svg.append(axis);
      const last = svgNode("text", {x:960,y:20,"text-anchor":"end"});last.textContent=formatTime(end);svg.append(last);
      lanes.forEach((lane,index) => {
        const y=55+index*65, label=svgNode("text",{x:5,y:y+4});label.textContent=(labels.get(lane.run.id)||lane.run.name||lane.run.arm).slice(0,30);svg.append(label,svgNode("line",{x1:220,x2:960,y1:y,y2:y,stroke:"#dbe4e5"}));
        const peak=Math.max(1,...lane.bins.map(b=>b.count));
        for(const bin of lane.bins) if(bin.count){
          const left=x(bin.start_us),right=x(bin.end_us),height=8+24*bin.count/peak;
          const bar=svgNode("rect",{x:left,y:y-height,width:Math.max(3,right-left),height,fill:"#087f77",opacity:.35,tabindex:0,role:"button",
            "aria-label":`${bin.count} events from ${formatTime(bin.start_us)} to ${formatTime(bin.end_us)}; zoom into interval`});
          const title=svgNode("title");title.textContent=`${bin.count} recorded events; ${formatTime(bin.start_us)} to ${formatTime(bin.end_us)}`;bar.append(title);
          const zoom=()=>{startInput.value=timeValue(bin.start_us);endInput.value=timeValue(bin.end_us);return refresh();};
          bar.onclick=()=>zoom().catch(failure);bar.onkeydown=e=>{if(["Enter"," "].includes(e.key)){e.preventDefault();zoom().catch(failure);}};svg.append(bar);
        }
        if(lane.total!==null){const total=svgNode("text",{x:220,y:y+24});total.textContent=`${lane.total} matching events across this window`;svg.append(total);}
        for (const event of lane.events) if (inWindow(event.sim_time_us)) {
          const mark=svgNode("circle",{cx:x(event.sim_time_us),cy:y,r:5,fill:color(event.type),opacity:event.inherited ? .45 : 1,tabindex:0,role:"button","aria-label":`${labels.get(lane.run.id)||lane.run.arm}: ${kinds[event.type]||event.type} at ${formatTime(event.sim_time_us)}, event ${event.seq}`});
          const title=svgNode("title");title.textContent=`${event.type} · ${formatTime(event.sim_time_us)} · phase ${event.phase} · #${event.seq}`;mark.append(title);
          mark.onclick=()=>choose(lane,event).catch(failure);mark.onkeydown=e=>{if(["Enter"," "].includes(e.key)){e.preventDefault();choose(lane,event).catch(failure);}};svg.append(mark);
        }
      });
      for (const edge of edges) {
        const parent=lanes.findIndex(l=>l.run.id===edge.parent_run_id), child=lanes.findIndex(l=>l.run.id===edge.child_run_id);
        if (parent<0||child<0||!edge.checkpoint||!inWindow(edge.checkpoint.sim_time_us)) continue;
        const at=x(edge.checkpoint.sim_time_us), path=svgNode("path",{d:`M ${at} ${55+parent*65} L ${at} ${55+child*65} l 10 -6 m -10 6 l 10 6`,fill:"none",stroke:"#7c4f9d","stroke-dasharray":"4 3",role:"img","aria-label":`Recorded branch at ${formatTime(edge.checkpoint.sim_time_us)} through parent commit ${edge.inherited_through_seq}`});svg.append(path);
      }
      chart.replaceChildren(svg);
    }
    async function load(lane, next=false) {
      const expected=generation;
      const response=await api(`/runs/${lane.run.id}/timeline?${query({view,start_us:String(start),end_us:String(end),filters:filter.value?{type:filter.value}:{},limit:Math.min(50,limit()),cursor:next?lane.cursor:null})}`);
      if (!current()||expected!==generation) return;
      const visible=response.data.filter(e=>routine.checked||filter.value||!e.presentation?.routine);
      lane.events=next?[...lane.events,...visible]:visible;lane.cursor=response.page.next_cursor;lane.loaded=true;
      const hidden=response.data.length-visible.length;
      const summary=node("summary",`${labels.get(lane.run.id)||lane.run.name||lane.run.arm} · ${lane.events.length} event details loaded${hidden?` · ${hidden} routine events hidden`:""}${lane.cursor?" · more available":" · end of timeline"}`), body=node("div",undefined,"event-list");
      for (const event of lane.events) body.append(action(`${formatTime(event.sim_time_us)} · ${kinds[event.type]||event.type} · #${event.seq}${event.inherited?" · inherited":""}`,()=>choose(lane,event)));
      lane.panel.replaceChildren(summary,body);
      if(lane.cursor){const more=action("Load more event details",async()=>{more.disabled=true;try{await load(lane,true);}finally{more.disabled=false;}});lane.panel.append(more);}
      draw();
    }
    async function refresh() {
      const low=timeMicros(startInput.value), high=timeMicros(endInput.value,true);
      if(low>high) throw new Error("Enter a timeline window with start no later than end.");
      start=low;end=high;++generation;++pick;
      detail.replaceChildren(node("p","Select a recorded event.","muted"));
      for(const lane of lanes){lane.events=[];lane.bins=[];lane.total=null;lane.cursor=null;lane.panel.replaceChildren(node("summary","Loading events…"));}
      draw();
      const expected=generation;
      await Promise.all(lanes.map(async lane=>{
        try {
          await Promise.all([load(lane), (async()=>{
            const response=await api("/run-activity",{method:"POST",body:JSON.stringify({run_id:lane.run.id,view,start_us:String(start),end_us:String(end),bins:60,event_type:filter.value,routine:routine.checked})});
            if(!current()||expected!==generation)return;
            lane.bins=response.data.bins;lane.total=response.data.total;draw();
          })()]);
        } catch(error) {
          if(current()&&expected===generation){lane.panel.open=true;lane.panel.append(node("p",`Activity could not be fully loaded: ${error.message}`,"missing"));}
          throw error;
        }
      }));
    }
    await refresh();
  };
}
