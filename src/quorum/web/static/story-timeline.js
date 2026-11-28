"use strict";
(() => {
  const {node, api, query, failure, limit} = window.quorum;
  const kinds = {"core.publish": "Information published", "core.delivered": "Information delivered", "core.delivery_skipped": "Delivery skipped", "core.decided": "Agent decision recorded", "core.held": "Hold outcome recorded", "core.observed": "Observer decision recorded", "market.order": "Order outcome recorded", "market.trade": "Trade executed", "market.sampled": "Market sample recorded"};
  const color = type => type === "market.trade" ? "#bd642c" : type === "core.held" ? "#7c4f9d" : type.startsWith("core.") ? "#087f77" : "#64798a";
  const timeLabel = value => {const n=BigInt(value), fraction=String(n%1000000n).padStart(6,"0").replace(/0+$/,"");return `${n/1000000n}${fraction?"."+fraction:""}s`;};
  const action = (text, fn) => {const b = node("button", text); b.type = "button"; b.onclick = () => Promise.resolve().then(fn).catch(failure); return b;};
  const svgNode = (tag, attributes = {}) => {const el = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const [k,v] of Object.entries(attributes)) el.setAttribute(k,String(v)); return el;};
  window.mountStoryTimeline = async (root, selected, view, current, conditions) => {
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
    const controls = node("div", undefined, "timeline-filters"), startInput = node("input"), endInput = node("input"), filter = node("select"), chart = node("div", undefined, "story-timeline-chart"), lists = node("div"), detail = node("section", undefined, "story-card");
    for (const [name,input,value] of [["Timeline start (μs)",startInput,start],["Timeline end (μs)",endInput,end]]) {input.value=String(value);input.inputMode="numeric";input.setAttribute("aria-label",name);const label=node("label",name);label.append(input);controls.append(label);}
    filter.setAttribute("aria-label", "Timeline event category");
    for (const [type,label] of [["","All recorded events"],...Object.entries(kinds)]) {const option=node("option",label);option.value=type;filter.append(option);}
    controls.append(filter, action("Apply timeline window", () => refresh()));
    detail.append(node("p", "Select a marker or a listed event to inspect its recorded evidence.", "muted"));
    const lanes = runs.map(run => ({run, events:[], cursor:null, loaded:false, panel:node("details")}));
    root.replaceChildren(node("h3", "Experiment evolution"), node("p", "Lanes share simulation time, not wall-clock time. Separate conditions are not branches. Event markers show only the loaded pages; use category/window filters or load the next page.", "muted"), controls, chart, detail, lists);
    root.append(node("p", edges.length ? `${edges.length} recorded parent/child connection(s). Dashed lines mark checkpoint boundaries; they do not imply that execution can resume.` : "No recorded branches in this view. Conditions are independent paired runs.", "muted"));
    if (edges.some(edge=>!edge.checkpoint)) root.append(node("p","Some branch timestamps are unavailable; those connections are not drawn.","missing"));
    for (const lane of lanes) lists.append(lane.panel);
    async function choose(lane, event) {
      const chosen = ++pick;
      const response = await api(`/runs/${event.source_run_id}/events/${event.id}?${query({view})}`);
      if (!current() || chosen !== pick) return;
      detail.replaceChildren(node("h3", kinds[event.type] || "Recorded event"), node("p", `${labels.get(lane.run.id) || lane.run.arm} · ${event.sim_time_us} μs · phase ${event.phase} · commit ${event.commit_seq}${event.inherited ? " · inherited from parent" : ""}`), node("p", "This is recorded sequence and outcome evidence. It does not infer the agent’s intent or causation.", "muted"), window.quorum.evidenceDetails("Event fields · " + event.type, response.data), action("Inspect state / agent view at this event", async () => {
        if (!current()) return;
        await window.quorum.openRun(lane.run.id, view, event);
        if (current()) document.getElementById("detail").scrollIntoView({behavior:"smooth"});
      }));
    }
    function draw() {
      const height = 65 + lanes.length * 65, svg = svgNode("svg", {viewBox:`0 0 1000 ${height}`, role:"group", "aria-label":"Recorded experiment event lanes"});
      const x = time => 220 + Number((BigInt(time) - start) * 740000n / (end-start || 1n)) / 1000;
      const inWindow = time => BigInt(time) >= start && BigInt(time) <= end;
      const axis = svgNode("text", {x:220,y:20});axis.textContent=timeLabel(start);svg.append(axis);
      const last = svgNode("text", {x:960,y:20,"text-anchor":"end"});last.textContent=timeLabel(end);svg.append(last);
      lanes.forEach((lane,index) => {
        const y=55+index*65, label=svgNode("text",{x:5,y:y+4});label.textContent=(labels.get(lane.run.id)||lane.run.name||lane.run.arm).slice(0,30);svg.append(label,svgNode("line",{x1:220,x2:960,y1:y,y2:y,stroke:"#dbe4e5"}));
        for (const event of lane.events) if (inWindow(event.sim_time_us)) {
          const mark=svgNode("circle",{cx:x(event.sim_time_us),cy:y,r:5,fill:color(event.type),opacity:event.inherited ? .45 : 1,tabindex:0,role:"button","aria-label":`${labels.get(lane.run.id)||lane.run.arm}: ${kinds[event.type]||event.type} at ${event.sim_time_us} μs, event ${event.seq}`});
          const title=svgNode("title");title.textContent=`${event.type} · ${event.sim_time_us} μs · phase ${event.phase} · #${event.seq}`;mark.append(title);
          mark.onclick=()=>choose(lane,event).catch(failure);mark.onkeydown=e=>{if(["Enter"," "].includes(e.key)){e.preventDefault();choose(lane,event).catch(failure);}};svg.append(mark);
        }
      });
      for (const edge of edges) {
        const parent=lanes.findIndex(l=>l.run.id===edge.parent_run_id), child=lanes.findIndex(l=>l.run.id===edge.child_run_id);
        if (parent<0||child<0||!edge.checkpoint||!inWindow(edge.checkpoint.sim_time_us)) continue;
        const at=x(edge.checkpoint.sim_time_us), path=svgNode("path",{d:`M ${at} ${55+parent*65} L ${at} ${55+child*65} l 10 -6 m -10 6 l 10 6`,fill:"none",stroke:"#7c4f9d","stroke-dasharray":"4 3",role:"img","aria-label":`Recorded branch at ${edge.checkpoint.sim_time_us} μs through parent commit ${edge.inherited_through_seq}`});svg.append(path);
      }
      chart.replaceChildren(svg);
    }
    async function load(lane, next=false) {
      const expected=generation;
      const response=await api(`/runs/${lane.run.id}/timeline?${query({view,start_us:String(start),end_us:String(end),filters:filter.value?{type:filter.value}:{},limit:Math.min(50,limit()),cursor:next?lane.cursor:null})}`);
      if (!current()||expected!==generation) return;
      lane.events=response.data;lane.cursor=response.page.next_cursor;lane.loaded=true;
      const summary=node("summary",`${labels.get(lane.run.id)||lane.run.name||lane.run.arm} · ${lane.events.length} events on this page${lane.cursor?" · more available":" · end of timeline"}`), body=node("div",undefined,"event-list");
      for (const event of lane.events) body.append(action(`${event.sim_time_us} μs · ${kinds[event.type]||event.type} · #${event.seq}${event.inherited?" · inherited":""}`,()=>choose(lane,event)));
      lane.panel.replaceChildren(summary,body);
      if(lane.cursor){const more=action("Next event page",async()=>{more.disabled=true;try{await load(lane,true);}finally{more.disabled=false;}});lane.panel.append(more);}
      draw();
    }
    async function refresh() {
      if(!/^\d+$/.test(startInput.value)||!/^\d+$/.test(endInput.value)||BigInt(startInput.value)>BigInt(endInput.value)) throw new Error("Enter a nonnegative timeline window with start no later than end.");
      start=BigInt(startInput.value);end=BigInt(endInput.value);++generation;++pick;
      detail.replaceChildren(node("p","Select a recorded event.","muted"));
      for(const lane of lanes){lane.events=[];lane.cursor=null;lane.panel.replaceChildren(node("summary","Loading events…"));}
      draw();
      await Promise.all(lanes.map(lane=>load(lane)));
    }
    await refresh();
  };
})();
