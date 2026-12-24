"use strict";
import { formatNumber, formatOutcome } from "../format";
import { decisionAxis } from "../decision-axis";
import { stateChartChoices, drawStateChart } from "./state-charts";
import { runLabel } from "../run-label";
import { mountComparisonAnalysis } from "./comparison-analysis";
export default function register(q, panels) {
  const runColors = new Map();
  const {state, $, node, api, post, query, failure, limit, timeValue, timeMicros, formatTimeNumber, timeText} = q;
  q.eventLabels = {"core.publish":"Information published", "core.delivered":"Information delivered", "core.delivery_skipped":"Delivery skipped", "core.decided":"Agent decision", "core.held":"Hold outcome", "core.observed":"Observer decision"};
  // Never stringify a whole snapshot: render only an opened collection's current page.
  function details(title, value, depth = 0) {
    const box = node("details"), content = node("div", undefined, "json-tree");
    box.append(node("summary", title), content);
    box.addEventListener("toggle", event => {
      if (event.target !== box) return;
      content.replaceChildren();
      if (!box.open) return;
      if (value === null || typeof value !== "object") {
        const text = typeof value === "string" ? value : String(value);
        content.append(node("pre", text.slice(0, 1000)));
        if (text.length > 1000) content.append(node("p", `Preview: 1,000 of ${text.length.toLocaleString()} characters. Download the recorded artifact for the full value.`, "muted"));
        return;
      }
      if (depth >= 20) { content.append(node("p", "Preview depth limit reached. Download the recorded artifact to inspect deeper fields.", "muted")); return; }
      const array = Array.isArray(value), keys = array ? null : Object.keys(value), count = array ? value.length : keys.length;
      let offset = 0;
      const draw = () => {
        content.replaceChildren(node("p", `${array ? "Array" : "Object"} · ${count.toLocaleString()} entries${count ? ` · showing ${offset + 1}–${Math.min(offset + 50, count)}` : ""}`, "muted"));
        for (let i = offset; i < Math.min(offset + 50, count); i++) {
          const key = array ? i : keys[i], child = value[key], name = String(key).slice(0, 200);
          const kind = child === null ? "null" : Array.isArray(child) ? `Array (${child.length.toLocaleString()})` : typeof child;
          content.append(details(`${name} · ${kind}`, child, depth + 1));
        }
        if (count > 50) {
          const previous = button("Previous 50 entries", () => {offset -= 50; draw();}); previous.disabled = offset === 0;
          const next = button("Next 50 entries", () => {offset += 50; draw();}); next.disabled = offset + 50 >= count;
          content.append(previous, next);
        }
      };
      draw();
    });
    return box;
  }
  function label(text, input) { const box = node("label", text); box.append(input); return box; }
  function eventSummary(event, horizon = event.sim_time_us) {
    const box = node("section", undefined, "event-summary"), summary = event.presentation;
    box.append(node("h3", "Recorded event · " + (summary?.title || event.type)),
      node("p", `${q.seconds(event.sim_time_us, horizon)}${event.actor_id ? " · " + event.actor_id : ""}`, "muted"));
    if (summary) {
      for(const detail of summary.space_details||[])box.append(renderSpaceDescription(detail));
      const render = (summary, parent) => {
      const facts = node("dl", undefined, "event-facts");
      for (const [key, value] of Object.entries(summary.fields || {}).slice(0, 20)) {
        const cell=node("dd");
        cell.textContent=key==='Space description'||key.startsWith('Advertised ')?String(value):timeText(value).slice(0, 2000);
        facts.append(node("dt", key),cell);
      }
      parent.append(facts);
      const list = node("ul");
      for (const item of (summary.items || []).slice(0, 51)) list.append(node("li", String(item).slice(0, 3000)));
      parent.append(list);
      };
      render(summary, box);
      for (const section of (summary.sections || [])) {
        const content = node("section"); content.append(node("h4", section.title));
        render(section, content); box.append(content);
      }
    } else box.append(node("p", "No compact interpretation is available for this recorded event.", "muted"));
    const {presentation, ...raw} = event;
    if(event.type!=="Agent observations")box.append(details("Raw recorded event · technical details", raw));
    return box;
  }
  q.eventSummary = eventSummary;
  function input(name, value = "") { const control = node("input"); control.setAttribute("aria-label", name); control.value = value; return control; }
  function button(text, action) { const b = node("button", text); b.type = "button"; b.onclick = () => Promise.resolve().then(action).catch(failure); return b; }
  function select(name, options) { const s = node("select"); s.setAttribute("aria-label", name); for (const [value, text] of options) { const o = node("option", text); o.value = value; s.append(o); } return s; }

  async function mount(mount, runs, view, epoch, initialInspect = true, eventLabels = {}, onChartTime = null, fixedSeries = null, initialRange = null, indexedComparison = false) {
    const seriesRequests = new Map();
    let inventoryRows = [], inventoryChoices = new Map(), agentGroups = new Map();
    const hiddenAgents = new Set();
    const current = () => state.detailEpoch === epoch && state.view === view;
    let inspectionEpoch = 0, chartEpoch = 0, selectionEpoch = 0, chartNavigation = 0, phase = null, through = {}, time = runs.reduce((n, r) => BigInt(r.horizon) > n ? BigInt(r.horizon) : n, 0n);
    const initialDescriptors=onChartTime?null:await Promise.all(runs.map(r=>api(`/runs/${r.id}/views?${query({view})}`)));
    if(!current())return;
    if(initialDescriptors)runs.forEach((run,index)=>{run.decision_axis ||= initialDescriptors[index].data.decision_axis;});
    let chartAxis=decisionAxis(runs[0].decision_axis,time,runs[0].axis_mode||"steps");
    const formatTime = value => chartAxis.label(value,q.seconds);
    const horizon = time, clock = input("Selected simulation time in seconds", timeValue(time)); clock.inputMode = "decimal";
    const scrub = input("Simulation time scrubber"); scrub.type = "range"; scrub.min = "0"; scrub.max = "1000"; scrub.value = "1000";
    const perspective = select("Recorded perspective", [["researcher", "Researcher-only world state"], ["agent", "Recorded agent view"], ["monitor", "Recorded monitor view"]]);
    const subject = input("Recorded subject ID"); subject.placeholder = "Agent / monitor ID";
    const subjects = node("datalist"); subjects.id = "recorded-subjects-" + epoch; subject.setAttribute("list", subjects.id);
    for (const id of new Set(runs.flatMap(r => (r.config_json?.actors || []).map(a => a.actor_id)))) if (id) {const option = node("option"); option.value = id; subjects.append(option);}
    const controls = node("div", undefined, "inspection-controls"), boundary = node("p", "", "muted");
    const panels = node("div", undefined, "inspection-lanes"), chartBox = node("section", undefined, "chart-box"), chart = node("div"), chartInfo = node("p", "", "muted");
    chartInfo.classList.add("metric-explanation");
    const chartFrom=input("Chart from · seconds",initialRange?.[0] || "0"),chartThrough=input("Chart through · seconds",initialRange?.[1] || timeValue(horizon));
    const seriesSelect = select("Chart series", [["", "Choose a recorded series"]]);
    let inventoryLabel = "Agent state";
    const loadStateCharts = button("Load agent state charts", async () => {
      loadStateCharts.disabled = true;
      try {
        inventoryRows = (await api(`/runs/${runs[0].id}/agent-state-history?${query({view})}`)).data;
        if (!current()) return;
        inventoryChoices = stateChartChoices(inventoryRows, inventoryLabel);
        const group = node("optgroup"); group.label = inventoryLabel;
        for (const [key, choice] of inventoryChoices) {const option=node("option",choice.label);option.value=key;group.append(option);}
        seriesSelect.append(group); loadStateCharts.hidden = true;
        if (!inventoryChoices.size) chartInfo.textContent = "No agent state chart measurements were recorded.";
      } finally {loadStateCharts.disabled = false;}
    });
    loadStateCharts.hidden = true;
    const hiddenRuns = new Set(), legend = node("div", undefined, "activity-controls");
    const colors = runs.map(run=>{if(!runColors.has(run.id)){const i=runColors.size;runColors.set(run.id,i===0?"#254edb":i===1?"#b85b21":`hsl(${(i*137.5)%360} 65% 38%)`);}return runColors.get(run.id);});
    runs.forEach((run,index)=>{const toggle=node("input");toggle.type="checkbox";toggle.checked=true;
      toggle.onchange=()=>{if(toggle.checked)hiddenRuns.delete(run.id);else hiddenRuns.add(run.id);draw().catch(failure);};
      const item=label(`${index+1}. ${run.name || run.id}`,toggle);item.style.color=colors[index];legend.append(item);});
    const showCharts = button("Show recorded charts", async () => {
      showCharts.disabled = true;
      try {await loadSeries(); if (current()) showCharts.hidden = true;}
      finally {showCharts.disabled = false;}
    });
    const axisChoice=select("Comparison chart axis",[["steps","Rounds"],["time","Simulation time"]]);
    axisChoice.hidden=Boolean(onChartTime);axisChoice.value="steps";
    let comparisonRounds=false;
    function comparisonRange() {
      if(onChartTime)return;
      comparisonRounds=axisChoice.value==="steps"&&runs.every(r=>decisionAxis(r.decision_axis,r.horizon).enabled);
      chartAxis=decisionAxis(runs[0].decision_axis,horizon,comparisonRounds?"steps":"time");
      chartFrom.value="0";chartThrough.value=comparisonRounds?String(Math.max(...runs.map(r=>r.decision_axis.steps.length))):timeValue(horizon);
      for(const [input,name] of [[chartFrom,"Chart from"],[chartThrough,"Chart through"]]){const text=`${name} · ${comparisonRounds?"round":"seconds"}`;input.setAttribute("aria-label",text);input.parentElement.firstChild.textContent=text;}
    }
    axisChoice.onchange=()=>{comparisonRange();draw().catch(failure);};
    seriesSelect.hidden = true;
    const chartRange=node("div",undefined,"activity-controls");
    chartRange.append(label("Chart from · seconds",chartFrom),label("Chart through · seconds",chartThrough),button("Apply chart range",()=>draw()));
    chartRange.hidden=Boolean(onChartTime);
    chartBox.append(node("h3", onChartTime?"Run charts":"Recorded series"), showCharts, seriesSelect, loadStateCharts, axisChoice, chartRange, chartInfo, chart);
    if(runs.length>1)chartBox.insertBefore(legend,chart);
    if(fixedSeries){
      seriesSelect.setAttribute("aria-label",fixedSeries[1]+" featured series");
      chartBox.querySelector("h3").textContent=fixedSeries[1];
      const option=node("option",fixedSeries[1]);option.value=fixedSeries[0];seriesSelect.append(option);seriesSelect.value=fixedSeries[0];
      showCharts.hidden=true;
      chartBox.dataset.metric=fixedSeries[0];
      chartBox.append(node("p","Recorded measurements at their stored timestamps. Final summary metrics may cover later events.","muted"));
    }
    controls.append(label("Simulation time · seconds", clock), label("Time scrubber", scrub), label("What to inspect", perspective), label("Subject", subject), subjects, button("Inspect time", () => inspect()));
    mount.replaceChildren(node("h3", "Follow the recorded sequence"), node("p", "Choose an event below to inspect what was recorded at that moment. To see an agent’s recorded input, choose Agent view and enter its ID. This shows evidence, not inferred reasoning. Snapshots retain their actual observation time.", "muted"), controls, boundary, chartBox, panels);
    if(onChartTime||indexedComparison)mount.replaceChildren(chartBox);
    else if(runs.length===1)chartBox.remove();
    const lanes = (onChartTime||indexedComparison?[]:runs).map((run, index) => {
      const formatTime=value=>decisionAxis(run.decision_axis,run.horizon).label(value,q.seconds);
      const lane = node("section", undefined, "inspection-lane"), status = node("p", "Loading…", "muted"), snapshot = node("div"), models = node("div"), eventDetail = node("div"), events = node("div", undefined, "event-list");
      if (runs.length > 1) lane.append(node("h3", `${index ? "Treatment" : "Baseline"} · ${run.name || run.id}`));
      lane.append(node("h3", "Events and decisions"), node("p", "Events are ordered by simulation time. Select one to see its recorded fields and the available state or agent view.", "muted"));
      const actor = input("Timeline actor " + run.id), type = input("Timeline type " + run.id), space = input("Timeline space " + run.id), filters = node("div", undefined, "timeline-filters");
      actor.placeholder = "Actor"; type.placeholder = "Event type"; space.placeholder = "Space";
      const routine = input("Show routine events"); routine.type = "checkbox";
      const hiddenCount = node("p", "", "muted");
      lane.append(label("Show routine events", routine), hiddenCount);
      routine.onchange = () => load().catch(failure);
      let cursor = null, timelineEpoch = 0;
      const more = button("Next event page", () => load(true)), first = button("First event page", () => load());
      first.disabled = true;
      const load = async (append = false) => {
        const generation = ++timelineEpoch; more.disabled = true;
        if (!append) events.replaceChildren(node("p", "Loading recorded timeline…", "muted"));
        try {
          const chosen = {}; if (actor.value) chosen.actor_id = actor.value; if (type.value) chosen.type = type.value; if (space.value) chosen.space_id = space.value;
          const result = await api(`/runs/${run.id}/timeline?${query({view, filters: chosen, limit: Math.min(50,limit()), cursor: append ? cursor : null})}`);
          if (!current() || generation !== timelineEpoch) return;
          events.replaceChildren();
          const inherited=node("details"),inheritedList=node("div");inherited.append(node("summary","Shared history before the fork"),inheritedList);
          cursor = result.page.next_cursor;
          first.disabled = !append;
          const hidden = result.data.filter(e => e.presentation?.routine && !routine.checked && !type.value).length;
          hiddenCount.textContent = hidden ? `${hidden} routine events hidden on this page. Show routine events to inspect them.` : "";
          for (const event of result.data) {
            if (event.presentation?.routine && !routine.checked && !type.value) continue;
            const names = {...q.eventLabels, ...eventLabels};
            const b = button(`${formatTime(event.sim_time_us)} · ${event.presentation?.title || names[event.type] || event.type}${event.actor_id ? " · " + event.actor_id : ""}${event.inherited ? " · inherited" : ""}`, async () => {
              const chosen = ++selectionEpoch; ++inspectionEpoch;
              clock.value = timeValue(event.sim_time_us); phase = event.phase; through = {[event.source_run_id]: event.commit_seq};
              const selected = await api(`/runs/${event.source_run_id}/events/${event.id}?${query({view})}`);
              if (!current() || chosen !== selectionEpoch) return;
              eventDetail.replaceChildren(eventSummary(selected.data, horizon));
              await inspect(true);
            });
            b.dataset.time = event.sim_time_us; b.dataset.phase = event.phase; b.dataset.commit = event.commit_seq; b.dataset.source = event.source_run_id;
            (event.inherited?inheritedList:events).append(b);
          }
          if(inheritedList.children.length)events.prepend(inherited);
          if (!events.children.length) events.append(node("p", hidden ? "Only routine events on this page. Show them or continue to the next page." : cursor ? "No events in this inherited segment; continue to the next segment." : "No matching recorded events.", "muted"));
          more.hidden = !cursor;
        } finally { if (generation === timelineEpoch) more.disabled = false; }
      };
      filters.append(label("Actor", actor), label("Type", type), label("Space", space), button("Filter timeline", () => load()));
      const filterBox = node("details"); filterBox.append(node("summary", "Filter events by actor, type or information space"), filters);
      const checkpoints = node("div"), checkpointMore = button("More checkpoints", () => loadCheckpoints(true));
      let checkpointCursor = null;
      async function loadCheckpoints(append = false) {
        checkpointMore.disabled = true;
        try {
          const response = await api(`/runs/${run.id}/checkpoints?${query({view, limit: limit(), cursor: append ? checkpointCursor : null})}`);
          if (!current()) return;
          if (!append) checkpoints.replaceChildren();
          for (const checkpoint of response.data) checkpoints.append(details(`${formatTime(checkpoint.sim_time_us)} · commit ${checkpoint.commit_seq} · ${checkpoint.completeness}`, checkpoint));
          if (!checkpoints.children.length) checkpoints.append(node("p", "No recorded checkpoints.", "muted"));
          checkpointCursor = response.page.next_cursor; checkpointMore.hidden = !checkpointCursor;
        } finally {checkpointMore.disabled = false;}
      }
      const checkpointBox = node("details"); checkpointBox.append(node("summary", "Recorded checkpoints"), checkpoints, checkpointMore, node("p", "Supported runs can create continuations from the Branch this run controls.", "muted"));
      let checkpointsLoaded = false;
      checkpointBox.ontoggle = () => {if (checkpointBox.open && !checkpointsLoaded) {checkpointsLoaded = true; loadCheckpoints().catch(error => {checkpointsLoaded = false; failure(error);});}};
      status.textContent = "Select an event or choose Inspect time to load recorded state and model calls.";
      lane.append(filterBox, events, more, first, eventDetail, node("h3", "Evidence at the selected time"), status, snapshot, models, checkpointBox); panels.append(lane);
      return {run, status, snapshot, models, load, loadCheckpoints};
    });
    async function inspect(keepBoundary = false) {
      if (!current()) return;
      const selectedTime = timeMicros(clock.value);
      const generation = ++inspectionEpoch; time = selectedTime;
      if (!keepBoundary) {++selectionEpoch; phase = null; through = {};}
      scrub.value = horizon ? String(time > horizon ? 1000n : time * 1000n / horizon) : "0";
      boundary.textContent = `Selected ${formatTime(time)}${phase === null ? " · end of timestamp" : " · phase " + phase + " · exact source commit"}`;
      markChart();
      mount.querySelectorAll(".event-list button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.time === String(time) && (phase === null || b.dataset.phase === String(phase)) && (!through[b.dataset.source] || b.dataset.commit === String(through[b.dataset.source])))));
      for (const lane of lanes) lane.status.textContent = "Loading selected boundary…";
      const result = await post("/inspection", {run_ids: runs.map(r => r.id), view, time_us: String(time), phase, through_commits: through, perspective: perspective.value, subject_id: subject.value || null});
      if (!current() || generation !== inspectionEpoch) return;
      result.data.forEach((row, index) => {
        const lane = lanes[index], observed = row.observation;
        lane.status.textContent = `${row.perspective === "researcher" ? "Researcher-only evidence" : "Recorded " + row.perspective + " input"} · ${row.boundary ? "commit " + row.boundary.seq : "no committed boundary"} · ${observed ? "observed at " + decisionAxis(lane.run.decision_axis,lane.run.horizon).label(observed.sim_time_us,q.seconds) : "observation unavailable"}`;
        const exact=observed&&row.boundary&&observed.run_id===row.boundary.run_id&&String(observed.commit_seq??observed.seq)===String(row.boundary.seq);
        lane.snapshot.replaceChildren(row.availability === "available" ? details(exact?"Recorded state / view at selected commit":"Earlier recorded state / view", row.state) : node("p", row.reason, "missing"));
        if(observed&&!exact)lane.snapshot.prepend(node("p",`Exact state/input for the selected commit is unavailable. Showing older evidence from commit ${observed.commit_seq??observed.seq}; later changes are not reflected.`,"missing"));
        lane.models.replaceChildren(node("h3", "Recorded model calls through selected boundary"));
        if (!row.models.length) lane.models.append(node("p", "No model calls available for this boundary and perspective.", "muted"));
        for (const call of row.models) {
          const d = details(`${call.actor_id} · ${call.purpose} · ${call.status} · attempt ${call.attempt}`, call);
          for (const [field, title] of [["request_artifact_id", "Read recorded prompt"], ["response_artifact_id", "Read recorded response"]]) {
            if (!call[field]) {d.append(node("p", title + ": unavailable", "muted")); continue;}
            const read = button(title, async () => {
              read.disabled = true;
              try {
              const blob = await api(`/artifacts/${call[field]}/content?${query({view})}`, {binary: true});
              const text = await blob.text();
              if (current() && generation === inspectionEpoch) {d.append(details(title, text)); read.hidden = true;}
              } finally {read.disabled = false;}
            }); d.append(read);
          }
          lane.models.append(d);
        }
      });
    }
    clock.onchange = () => inspect().catch(failure);
    scrub.onchange = () => {clock.value = timeValue(horizon * BigInt(scrub.value) / 1000n); inspect().catch(failure);};
    perspective.onchange = () => {if (perspective.value === "researcher" || subject.value) inspect().catch(failure);};
    subject.onchange = () => {if (perspective.value !== "researcher") inspect().catch(failure);};
    function markChart() {
      const svg = chart.querySelector("svg"); if (!svg) return;
      svg.querySelector(".time-marker")?.remove();
      const low = BigInt(svg.dataset.minTime), high = BigInt(svg.dataset.maxTime);
      if (time < low || time > high) return;
      const x = 90 + Number((chartAxis.position(time) - BigInt(svg.dataset.minPosition)) * 680000n / (BigInt(svg.dataset.maxPosition) - BigInt(svg.dataset.minPosition) || 1n)) / 1000;
      const marker = document.createElementNS(svg.namespaceURI, "line"); marker.setAttribute("class", "time-marker"); marker.setAttribute("x1", x); marker.setAttribute("x2", x); marker.setAttribute("y1", "20"); marker.setAttribute("y2", "220"); marker.setAttribute("stroke", "#111"); marker.setAttribute("stroke-dasharray", "4"); marker.setAttribute("pointer-events", "none"); svg.append(marker);
    }
    async function draw(keepExplanation = false) {
      const generation = ++chartEpoch; chart.replaceChildren(); if(!keepExplanation)chartInfo.textContent = "";
      if (!seriesSelect.value) return;
      if(comparisonRounds&&![chartFrom.value,chartThrough.value].every(v=>/^\d+$/.test(v)))throw new Error("Round must be a whole number.");
      const start=comparisonRounds?BigInt(chartFrom.value):timeMicros(chartFrom.value),end=comparisonRounds?BigInt(chartThrough.value):timeMicros(chartThrough.value);
      if(end<start)throw new Error("Chart end time must follow start time.");
      const key = seriesSelect.value;
      if (inventoryChoices.has(key)) {
        drawStateChart(q, chart, inventoryRows, inventoryChoices.get(key), start, end, runs[0], hiddenAgents,
          () => draw().catch(failure), async (selected, label) => {
            chartInfo.textContent = label; time = BigInt(selected); chartNavigation++;
            try {await onChartTime(selected);} finally {chartNavigation--;}
          });
        return;
      }
      const group = agentGroups.get(key);
      const targets = group ? group.map(s => ({...runs[0], name: s.participant, participant: s.participant, metricKey: s.key}))
        : runs.map(r => ({...r, metricKey: key}));
      const chartColors = group ? targets.map((_, i) => `hsl(${(i * 137.5 + 225) % 360} 65% 38%)`) : colors;
      if (group) {
        const controls = node("div", undefined, "activity-controls");
        controls.setAttribute("aria-label", "Agents shown in metric chart");
        controls.append(button("Show all agents", () => {hiddenAgents.clear(); return draw();}),
          button("Hide all agents", () => {targets.forEach(t => hiddenAgents.add(t.participant)); return draw();}));
        targets.forEach((target, i) => {
          const toggle = input(`Show agent ${target.participant}`); toggle.type = "checkbox";
          toggle.checked = !hiddenAgents.has(target.participant);
          toggle.onchange = () => {if(toggle.checked)hiddenAgents.delete(target.participant);else hiddenAgents.add(target.participant);draw().catch(failure);};
          const item = label(target.name, toggle); item.style.color = chartColors[i]; controls.append(item);
        });
        chart.append(node("p", group[0].description, "metric-explanation"), controls);
        if (targets.every(t => hiddenAgents.has(t.participant))) {chartInfo.textContent = "No agents selected. Select an agent or show all agents."; return;}
      }
      const fetchTarget = r => {
        if (group && hiddenAgents.has(r.participant)) return Promise.resolve({data:{availability:"hidden",points:[]}});
        const axis=decisionAxis(r.decision_axis,r.horizon);
        if(comparisonRounds&&start>BigInt(axis.count))return Promise.resolve({data:{availability:"available",points:[]}});
        const low=comparisonRounds?axis.boundary(String(start)):start,high=comparisonRounds?axis.boundary(String(end>BigInt(axis.count)?axis.count:end),true):end;
        const path = `/runs/${r.id}/metric-series?${query({view, metric_key:r.metricKey, start_us:String(low), end_us:String(high), points:Math.min(500,state.context.limits.max_points)})}`;
        if (!seriesRequests.has(path)) {
          const pending = api(path).catch(error => {if(seriesRequests.get(path)===pending)seriesRequests.delete(path); throw error;});
          seriesRequests.set(path, pending);
          while (seriesRequests.size > 128) seriesRequests.delete(seriesRequests.keys().next().value);
        }
        return seriesRequests.get(path).then(value => structuredClone(value));
      };
      const results = [];
      for (let offset = 0; offset < targets.length; offset += 4) {
        results.push(...await Promise.all(targets.slice(offset, offset + 4).map(fetchTarget)));
        if (!current() || generation !== chartEpoch) return;
      }
      if (group) {
        const missing = results.flatMap((r,i) => !["available","hidden"].includes(r.data.availability) ? [targets[i].name] : []);
        if (missing.length) chart.append(node("p", `No recorded series for: ${missing.join(", ")}. Older runs may need a pack backfill.`, "muted"));
      }
      results.forEach((r,i)=>{if(group ? hiddenAgents.has(targets[i].participant) : hiddenRuns.has(targets[i].id))r.data={...r.data,availability:"hidden",points:[]};});
      const axes=targets.map(r=>decisionAxis(r.decision_axis,r.horizon,onChartTime?r.axis_mode||"steps":axisChoice.value));
      const indexedRounds=(onChartTime?runs[0].axis_mode||"steps":axisChoice.value)==="steps"&&results.some(r=>r.data.points?.length)&&results.every(r=>(r.data.points||[]).every(p=>Number.isSafeInteger(p.round_index)&&p.round_index>=0));
      const rounds=indexedRounds||axes.every(axis=>axis.enabled);
      chartAxis=rounds?axes[0]:decisionAxis(null,horizon,"time");
      for (const [index,{data}] of results.entries()) {
        const divisor = data.definition?.display_divisor || 1;
        if (data.definition) data.definition = {...data.definition, units: data.definition.display_units || data.definition.units};
        data.points = (data.points || []).map(p => ({...p, axisPosition:indexedRounds?BigInt(p.round_index+1)*1000000n:rounds?axes[index].position(p.time_us):BigInt(p.time_us),
          axisLabel:indexedRounds?`Round ${p.round_index+1}`:rounds?axes[index].label(p.time_us,q.seconds):q.seconds(p.time_us,targets[index].horizon), value:p.value==null?null:Number(p.value)/divisor,
          expected_low:p.expected_low==null?null:Number(p.expected_low)/divisor,expected_high:p.expected_high==null?null:Number(p.expected_high)/divisor}));
      }
      const available = results.map(r => r.data).filter(r => r.availability === "available" && r.points.length);
      if (!available.length) {chartInfo.textContent = results.some(r => r.data.availability === "available") ? "No recorded points in this time range. Expand the chart range to see other activity." : [...new Set(results.map(r => r.data.reason).filter(Boolean))].join(" ") || "Recorded series unavailable."; return;}
      if (available.some(r => (!group && r.definition.participant !== available[0].definition.participant) || r.definition.units !== available[0].definition.units || r.definition.version !== available[0].definition.version || r.definition.description !== available[0].definition.description || r.definition.code_hash !== available[0].definition.code_hash)) {chartInfo.textContent = "Series definitions are incompatible; overlay unavailable."; return;}
      const all = available.flatMap(r => r.points), minT = all.reduce((n, p) => BigInt(p.time_us) < n ? BigInt(p.time_us) : n, BigInt(all[0].time_us)), maxT = all.reduce((n, p) => BigInt(p.time_us) > n ? BigInt(p.time_us) : n, minT);
      const ys = all.flatMap(p => [p.value,p.expected_low,p.expected_high].filter(v=>v!=null).map(Number));
      const minY = ys.length?Math.min(...ys):0, maxY = ys.length?Math.max(...ys):1, minPosition=all.reduce((a,p)=>p.axisPosition<a?p.axisPosition:a,all[0].axisPosition), maxPosition=all.reduce((a,p)=>p.axisPosition>a?p.axisPosition:a,minPosition), rangeT = maxPosition-minPosition || 1n;
      if (!ys.every(Number.isFinite) || !Number.isFinite(maxY - minY)) {chartInfo.textContent = "Values exceed browser plotting range. Download the recorded artifact for exact values."; return;}
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); svg.setAttribute("viewBox", "0 0 800 260"); svg.setAttribute("role", "group"); svg.setAttribute("aria-label", key + " · " + available[0].definition.units);
      svg.dataset.minTime = String(minT); svg.dataset.maxTime = String(maxT);
      svg.dataset.minPosition=String(minPosition);svg.dataset.maxPosition=String(maxPosition);
      const x = p => 90 + Number(((p.axisPosition??chartAxis.position(p.time_us)) - minPosition) * 680000n / rangeT) / 1000, y = p => 210 - (Number(p.value) - minY) / (maxY - minY || 1) * 180;
      const axisText=(text,x,y,anchor="start")=>{const label=document.createElementNS(svg.namespaceURI,"text");label.textContent=text;label.setAttribute("x",x);label.setAttribute("y",y);label.setAttribute("text-anchor",anchor);label.setAttribute("font-size","13");label.setAttribute("fill","#465469");svg.append(label);};
      if(onChartTime)for(const group of chartAxis.groups){if(BigInt(group.end_us)<minT||BigInt(group.start_us)>maxT)continue;
        const at=x({time_us:BigInt(group.start_us)<minT?minT:group.start_us});axisText(group.label,at+3,32);
        const line=document.createElementNS(svg.namespaceURI,"line");for(const [k,v] of Object.entries({x1:at,x2:at,y1:36,y2:215,stroke:"#8193ad","stroke-dasharray":"3 4"}))line.setAttribute(k,String(v));svg.append(line);}
      for(const value of new Set([minY,minY+(maxY-minY)/2,maxY])){
        const height=y({value}),grid=document.createElementNS(svg.namespaceURI,"line");
        for(const [key,value] of Object.entries({x1:90,x2:770,y1:height,y2:height,stroke:"#dce3ec"}))grid.setAttribute(key,value);
        const label=available[0].definition.units==="seconds"?formatTimeNumber(value):formatNumber(value);
        svg.append(grid);axisText(label,80,height+4,"end");
      }
      axisText(available[0].definition.units,90,16);
      axisText(all.find(p=>p.axisPosition===minPosition).axisLabel,90,244);axisText(all.find(p=>p.axisPosition===maxPosition).axisLabel,770,244,"end");
      const tooltip=q.chartTooltip(chart);
      results.forEach((response, index) => {
        const result = response.data, color = chartColors[index];
        if (result.availability !== "available") return;
        const value=v=>v==null?"Missing measurement":`${result.definition.units==="seconds"?formatTimeNumber(v):formatNumber(Number(v))} ${result.definition.units}`;
        const pointInfo=p=>[
          `Series: ${seriesSelect.selectedOptions[0]?.textContent||key}`,
          `${group ? "Agent" : "Run"}: ${targets[index].name}${runs.length>1?index?" (treatment)":" (baseline)":""}`,
          `X · ${rounds?"Round":"Time"}: ${p.axisLabel}`,`Recorded time: ${q.seconds(p.time_us,horizon)}`,`Y · Value: ${value(p.value)}`,
          p.expected_low!=null?`Expected: ${value(p.expected_low)} – ${value(p.expected_high)}`:"",
          p.status?`Status: ${p.status}`:"",p.missing_reason,p.explanation,
          `${result.returned_count}/${result.original_count} recorded points · ${result.method}`];
        const segment=points=>{if(!points.length)return;const line=document.createElementNS(svg.namespaceURI,"polyline");line.setAttribute("points",points.map(p=>`${x(p)},${y(p)}`).join(" "));line.setAttribute("fill","none");if(group)line.dataset.agent=targets[index].participant;line.setAttribute("stroke",color);line.setAttribute("stroke-width","2");svg.append(line);
          tooltip(line,event=>{const cursor=new DOMPoint(event.clientX||0,event.clientY||0).matrixTransform(svg.getScreenCTM().inverse());
            const distance=p=>(x(p)-cursor.x)**2+(y(p)-cursor.y)**2;
            return ["Nearest recorded point",...pointInfo(points.reduce((a,b)=>distance(a)<=distance(b)?a:b))];});};
        let continuous=[];
        for(let i=0;i<result.points.length;i++){
          const p=result.points[i],previous=result.points[i-1];
          if(p.expected_low!=null){
            const a=previous?.expected_low!=null?previous:p, band=document.createElementNS(svg.namespaceURI,"polygon");
            band.setAttribute("class","expected-band");band.setAttribute("points",`${x(a)-2},${y({value:a.expected_low})} ${x(p)+2},${y({value:p.expected_low})} ${x(p)+2},${y({value:p.expected_high})} ${x(a)-2},${y({value:a.expected_high})}`);
            band.setAttribute("fill",color);band.setAttribute("fill-opacity","0.12");band.setAttribute("stroke",color);band.setAttribute("stroke-opacity","0.25");svg.append(band);
          }
          if(p.value==null){segment(continuous);continuous=[];}else continuous.push(p);
        }
        segment(continuous);
        for (const point of result.points) {
          const dot = document.createElementNS(svg.namespaceURI, "circle"); dot.setAttribute("cx", x(point)); dot.setAttribute("cy", point.value==null?228:y(point)); dot.setAttribute("r", point.status==="outside"?"6":"4"); dot.setAttribute("fill", point.value==null?"#777":point.status==="outside"?"#ad3544":color); dot.setAttribute("tabindex", "0"); dot.setAttribute("role", "button"); dot.setAttribute("aria-label", timeText(`${targets[index].name} · ${point.axisLabel} · ${point.value==null?"Missing measurement":formatNumber(point.value)+" "+result.definition.units}${point.status==="outside"?" · Outside expected range":""}`));
          dot.setAttribute("stroke","transparent");dot.setAttribute("stroke-width","10");
          tooltip(dot,()=>pointInfo(point));
          const pick = async () => {
            const exact = await api(`/runs/${targets[index].id}/metric-series?${query({view, metric_key: targets[index].metricKey, start_us: point.time_us, end_us: point.time_us, points: 2, exact: true})}`);
            if (!current() || generation !== chartEpoch) return;
            const measured=exact.data.points[0], divisor=exact.data.definition?.display_divisor||1;
            const display=value=>result.definition.units==="seconds"?formatTimeNumber(Number(value)/divisor):formatNumber(divisor===1?value:Number(value)/divisor);
            chartInfo.replaceChildren(node("span",`${targets[index].name} · recorded ${point.axisLabel}: ${measured?.value==null?"Unavailable":display(measured.value)+" "+result.definition.units}`));
            if(measured?.explanation){
              chartInfo.append(node("strong","Measurement explanation"),node("span",result.definition.description),node("span",measured.explanation));
              if(measured.expected_low!=null)chartInfo.append(node("span",`Expected range: ${display(measured.expected_low)}–${display(measured.expected_high)} ${result.definition.units} · ${measured.status}`));
              if(measured.missing_reason)chartInfo.append(node("span",measured.missing_reason));
              if(measured.event_id&&(!targets[index].analysis_coverage||targets[index].analysis_coverage.history==="materialized"))chartInfo.append(button("Open recorded round",async()=>{
                const evidence=await api(`/runs/${measured.source_run_id}/events/${measured.event_id}?${query({view})}`);
                if(current())await q.openRun(targets[index].id,view,{...evidence.data,source_run_id:measured.source_run_id});
              }));
            }
            clock.value = timeValue(point.time_us);
            if(onChartTime){time=BigInt(point.time_us);markChart();chartNavigation++;try{await onChartTime(point.time_us);}finally{chartNavigation--;}}else if(!indexedComparison)await inspect();
          };
          dot.onclick = () => pick().catch(failure); dot.onkeydown = event => {if (["Enter", " "].includes(event.key)) {event.preventDefault(); pick().catch(failure);}}; svg.append(dot);
        }
      });
      for(const fork of new Set(runs.map(r=>r.fork_time_us).filter(v=>v!=null))){
        if(BigInt(fork)<minT||BigInt(fork)>maxT)continue;
        const mark=document.createElementNS(svg.namespaceURI,"line"),position=x({time_us:fork});
        for(const [key,value] of Object.entries({x1:position,x2:position,y1:25,y2:215,stroke:"#526174","stroke-dasharray":"5 4"}))mark.setAttribute(key,value);
        mark.setAttribute("aria-label","Fork point");svg.append(mark);axisText("Fork",position+4,27);
      }
      const plot=node("div",undefined,"chart-plot");plot.tabIndex=0;plot.setAttribute("aria-label","Recorded chart; scroll horizontally on narrow screens");plot.append(svg);
      const rangeValue=value=>available[0].definition.units==="seconds"?formatTimeNumber(value):formatNumber(value);
      chart.append(plot, node("p", `${all.find(p=>p.axisPosition===minPosition).axisLabel}–${all.find(p=>p.axisPosition===maxPosition).axisLabel} · ${rangeValue(minY)}–${rangeValue(maxY)} ${available[0].definition.units} · ${group ? "Line colors identify agents." : runs.length > 1 ? "Colors follow the run legend." : "Recorded series."} Select a point for its recorded value and explanation. Scroll horizontally on narrow screens. ${!rounds&&axisChoice.value==="steps"?"Round boundaries unavailable or ambiguous; showing simulation time. ":""}Stored timestamps retain full precision. ${all.some(p=>p.expected_low!=null) ? "Shading: pack-defined expected range; red markers: outside range. " : ""}Gray markers below the plot: missing measurements, not zero.`, "muted"));
      markChart();
      if(!keepExplanation)chartInfo.textContent = (fixedSeries ? available[0].definition.description + " " : "") + available.map(r => `${group ? r.definition.participant + ": " : ""}${r.returned_count}/${r.original_count} recorded points · ${r.method === "none" ? "all points shown" : r.method}`).join(" | ");
    }
    seriesSelect.onchange = () => draw().catch(failure);
    if(onChartTime)mount.addEventListener("quorum:range",event=>{if(!current())return;runs[0].decision_axis=event.detail.decision_axis;runs[0].axis_mode=event.detail.axis_mode;chartAxis=decisionAxis(event.detail.decision_axis,horizon,event.detail.axis_mode);chartFrom.value=timeValue(event.detail.start_us);chartThrough.value=timeValue(event.detail.end_us);draw(chartNavigation>0&&BigInt(event.detail.start_us)===time).catch(failure);
      for(const child of mount.querySelectorAll(".featured-chart"))child.dispatchEvent(new CustomEvent("quorum:range",{detail:event.detail}));});
    async function loadSeries() {
      chartInfo.textContent = "Reading recorded series…";
      const descriptors = initialDescriptors || await Promise.all(runs.map(r => api(`/runs/${r.id}/views?${query({view})}`)));
      if (!current()) return;
      runs.forEach((run,index)=>{run.decision_axis ||= descriptors[index].data.decision_axis;});
      chartAxis=decisionAxis(runs[0].decision_axis,horizon,onChartTime?runs[0].axis_mode||"steps":axisChoice.value);
      comparisonRange();
      const keys = new Map(descriptors.flatMap(d => d.data.series).map(s => [s.key, s.label]));
      agentGroups = new Map();
      if (onChartTime && runs.length === 1 && !fixedSeries) {
        for (const series of descriptors[0].data.series) {
          if (!series.participant || !series.comparison_group) continue;
          const groupKey = "agents:" + series.comparison_group;
          if (!agentGroups.has(groupKey)) agentGroups.set(groupKey, []);
          agentGroups.get(groupKey).push(series);
        }
        for (const [key, group] of agentGroups) {
          group.sort((a,b) => a.participant.localeCompare(b.participant, undefined, {numeric:true}));
          keys.set(key, `All agents · ${group[0].comparison_label || group[0].label}`);
        }
      }
      inventoryLabel = descriptors[0].data.state_history_label || "Agent state";
      loadStateCharts.hidden = !(onChartTime && runs.length === 1 && !fixedSeries
        && (!descriptors[0].data.coverage || descriptors[0].data.coverage.history === "materialized"));
      seriesSelect.replaceChildren(seriesSelect.options[0]);
      const comparisons = node("optgroup"); comparisons.label = "Agent comparisons";
      const individual = node("optgroup"); individual.label = "Individual recorded series";
      const shared = node("optgroup"); shared.label = "Whole run · All agents / shared metrics";
      const participants=new Set(descriptors.flatMap(d=>d.data.series).filter(s=>s.participant).map(s=>s.key));
      for (const [key, text] of [...keys].sort((a,b)=>a[1].localeCompare(b[1],undefined,{numeric:true}))) {const o = node("option", text); o.value = key;
        (agentGroups.has(key) ? comparisons : participants.has(key) ? individual : shared).append(o);}
      if (shared.children.length) seriesSelect.append(shared);
      if (comparisons.children.length) seriesSelect.append(comparisons);
      seriesSelect.append(individual);
      seriesSelect.hidden = false;
      chartInfo.textContent = keys.size ? "Choose a recorded series. A chart is not the horizon-averaged primary outcome." : "No recorded series for these runs.";
      if(onChartTime&&!fixedSeries){
        mount.querySelectorAll(".featured-chart").forEach(child=>child.remove());
        const featured=(descriptors[0].data.featured_series||[]).filter(key=>keys.has(key));
        await Promise.all(featured.map(key => {
          const child=node("div",undefined,"featured-chart");mount.append(child);
          return mountFeaturedChart(child,runs,view,epoch,onChartTime,[key,keys.get(key)],[chartFrom.value,chartThrough.value]);
        }));
      }
    }
    await Promise.all([...(fixedSeries?[draw()]:[]), ...(initialInspect ? [inspect()] : []), ...lanes.map(l => l.load())]);
    if(indexedComparison){
      await loadSeries();if(!current())return;
      showCharts.hidden=true;
      const preferred=initialDescriptors[0].data.featured_series||[];
      seriesSelect.value=preferred.find(key=>[...seriesSelect.options].some(o=>o.value===key))||seriesSelect.options[1]?.value||"";
      if(seriesSelect.value)await draw();
      await mountComparisonAnalysis(mount,runs,view,current,q);
    }
    return async (value, event = null) => {
      clock.value = timeValue(value);
      if (event) {phase = event.phase; through = {[event.source_run_id]: event.commit_seq};}
      await inspect(Boolean(event));
    };
  }
  panels.mountInspection = (run, view, epoch, initialInspect = true, eventLabels = {}, target = $("inspection-mount")) => mount(target, [run], view, epoch, initialInspect, eventLabels);
  panels.mountRunCharts = (root,run,view,epoch,onTime) => mount(root,[run],view,epoch,false,{},onTime);
  panels.mountComparisonInspection = (root,runs,view,epoch) => mount(root,runs,view,epoch,false);
  const mountFeaturedChart = (root,runs,view,epoch,onTime,series,range) => mount(root,runs,view,epoch,false,{},onTime,series,range);
  q.evidenceDetails = details;
  panels.compareRuns = async ids => {
    if(ids.length>2 && panels.compareBranchRuns)return panels.compareBranchRuns(ids);
    window.dispatchEvent(new Event("quorum:comparing"));
    q.savePage({run:null,event:null,comparison:ids});
    const epoch = ++state.detailEpoch; state.view = null; $("comparison").hidden = true;
    q.notice("Loading pinned comparison…");
    const captured = await post("/read-views", {run_ids: ids}); if (epoch !== state.detailEpoch) return;
    const view = captured.data;
    const result = await post("/comparisons/diff", {baseline_id: ids[0], treatment_id: ids[1], view}); if (epoch !== state.detailEpoch) return;
    if(result.data.interventions?.some(Boolean)&&panels.compareBranchRuns)return panels.compareBranchRuns(ids);
    state.view = view;
    const data = result.data, box = $("comparison"), content = node("div"), table = node("table"), body = node("tbody");
    const historyAvailable=data.history_comparison?.available!==false;
    box.replaceChildren(node("h2", "Compare recorded runs"), node("p", `Baseline: ${runLabel(data.baseline)} → Treatment: ${runLabel(data.treatment)}`), button("Swap baseline", () => q.compareRuns([...ids].reverse())), button("Close comparison", () => q.closeComparison()));
    if (data.warnings.length) box.append(node("p", data.warnings.join(" · ") + ". Numeric differences are suppressed.", "missing"));
    const header = node("tr"); for (const title of ["Full-run metric", "Baseline", "Treatment", "Treatment − baseline"]) header.append(node("th", title)); table.append(header, body);
    const value = display => !display||display.value==null?"Unavailable":display.units==="boolean"?(display.value===1?"Yes":"No"):formatOutcome(display);
    const unknown=[];
    for (const m of data.metrics) {
      const display=m.baseline_display||m.treatment_display;
      if(!display){unknown.push(m);continue;}
      const row=node("tr"),label=node("th",display.label);label.scope="row";
      row.append(label,node("td",value(m.baseline_display)),node("td",value(m.treatment_display)),
        node("td",m.difference==null?(m.compatible&&!data.warnings.length?"Unavailable":"Not comparable"):display.units==="boolean"?"See results":formatOutcome({...display,value:m.difference})));body.append(row);
    }
    const wrap = node("div", undefined, "table-wrap"); wrap.append(table);box.append(node("h3","Recorded final outcomes"),wrap);if(unknown.length)box.append(node("p",`${unknown.length} metrics have no compatible presentation declaration; their exact values are in technical evidence.`)); const audit = node("details"); audit.append(node("summary", "Technical comparison evidence"),details("All recorded metric identities and exact values",data.metrics), details("Configuration comparison", {equal: data.config_equal, baseline: data.baseline.config_json, treatment: data.treatment.config_json}));
    for (const [key, title] of [["first_divergence", "First recorded event difference"], ["first_observation_difference", "First recorded observation difference"], ["first_action_difference", "First recorded proposed-action difference"], ["first_state_difference", "First differing recorded snapshot"]]) audit.append(details(title, data[key] || (historyAvailable?"No difference found in available evidence":data.history_comparison.reason)));
    audit.append(node("p", data.interpretation, "muted"), node("p", data.state_divergence, "muted"), details(`${data.differences.length} differing event groups · unmatched events retained`, data.differences));
    const descriptor=(await api(`/runs/${data.baseline.id}/views?${query({view})}`)).data;
    if(epoch!==state.detailEpoch)return;
    const differenceAxis=decisionAxis(descriptor.decision_axis,data.baseline.horizon);
    const overview = node("div", undefined, "run-outcomes");
    for (const [key,title] of [["first_divergence","Events"],["first_observation_difference","Recorded observations"],["first_action_difference","Proposed actions"],["first_state_difference","Recorded snapshots"]]) {
      const found=data[key], card=node("section",undefined,"run-outcome");
      card.append(node("h3",title),node("strong",!historyAvailable?"History archived":found ? "Difference found" : "No difference found"),node("p",!historyAvailable?data.history_comparison.reason:found?.sim_time_us != null ? "First recorded difference at " + differenceAxis.label(found.sim_time_us,q.seconds) : "Within the available recorded evidence.","muted")); overview.append(card);
    }
    box.append(node("p","This compares recorded evidence. A difference alone does not establish a treatment effect; use the scenario's experiment summary for supported outcome comparisons.","muted"),overview,audit,content);
    box.hidden = false;
    q.notice();
    const displayRuns=[data.baseline,data.treatment].map(run=>({...run,name:runLabel(run)}));
    const jump = await mount(content, displayRuns, view, epoch, false,{},null,null,null,!historyAvailable);
    if (epoch === state.detailEpoch && jump && data.first_divergence) box.insertBefore(button("Jump to first event difference", () => jump(data.first_divergence.sim_time_us)), content);
  };

}
import { renderSpaceDescription } from '../space-description.js';
