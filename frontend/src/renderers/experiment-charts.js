"use strict";
import { decisionAxis } from "../decision-axis";
import { formatNumber } from "../format";

const runLabel = s => `${s.arm || s.name || s.run_id} · seed ${s.seed ?? "unknown"}`;

export async function loadChartRuns(ids, fetchRun, receive, active) {
  let next = 0, stopped = false;
  await Promise.all(Array.from({length: Math.min(3, ids.length)}, async () => {
    while (!stopped && active() && next < ids.length) {
      const id = ids[next++];
      try {
        const response = await fetchRun(id);
        if (!stopped && active()) receive(response);
      } catch (error) { stopped = true; throw error; }
    }
  }));
}

export default function register(q, panels) {
  const {node, api, query, state, seconds} = q;
  panels.mountExperimentCharts = async (root, id, current) => {
    root.append(node("h3", "Charts across runs"));
    root.classList.add("experiment-chart");
    const status = node("p", "Loading recorded metrics…", "muted"), choice = node("select"), plot = node("div",undefined,"experiment-chart-plot"), legend = node("aside", undefined, "run-legend");
    choice.setAttribute("aria-label", "Experiment metric");
    const label = node("label", "Metric"); label.append(choice);
    const layout=node("div",undefined,"experiment-chart-layout"), toolbar=node("div",undefined,"experiment-chart-toolbar");
    const axisChoice=node("select"),axisLabel=node("label","Horizontal axis");
    axisChoice.setAttribute("aria-label","Experiment chart axis");
    axisChoice.append(new Option("Rounds","steps"),new Option("Simulation time","time"));
    axisChoice.value=state.page?.experiment_axis_mode||"steps";axisLabel.append(axisChoice);
    axisChoice.onchange=()=>{q.savePage?.({experiment_axis_mode:axisChoice.value});if(data)draw();};
    toolbar.append(label,axisLabel,status);layout.append(plot,legend);root.append(toolbar,layout);
    const legendTitle=node("strong","Runs"), search=node("input"), list=node("div",undefined,"run-legend-list"), actions=node("div",undefined,"run-legend-actions");
    search.type="search";search.placeholder="Find a run…";search.setAttribute("aria-label","Find chart runs");
    const checks=new Map(),colors=new Map();
    legend.setAttribute("aria-label","Chart run visibility");legend.append(legendTitle,search,actions,list);
    let generation = 0, data = null, controller = null, progressText = "";
    const hidden = new Set();
    for(const [title,show] of [["Show all",true],["Hide all",false]]){
      const action=node("button",title);action.type="button";action.onclick=()=>{if(!data)return;data.series.forEach(s=>show?hidden.delete(s.run_id):hidden.add(s.run_id));draw();};actions.append(action);
    }
    const filter=()=>{const term=search.value.trim().toLowerCase();for(const item of list.children)item.hidden=!item.dataset.search.includes(term);};
    search.oninput=filter;
    const catalog = (await api(`/experiments/${id}/charts`)).data;
    if (!current()) return;
    if(catalog.pending_runs?.length){
      const pending=node("details");pending.append(node("summary",`${catalog.pending_runs.length} simulation summaries · full evidence not imported`));
      for(const run of catalog.pending_runs){
        const efficiency=run.metrics?.allocative_efficiency_percent;
        pending.append(node("p",`Seed ${run.seed} · ${run.arm} · simulation ${run.simulation_status} · provisional allocative efficiency ${typeof efficiency==="number"?formatNumber(efficiency)+"%":"unavailable"}. Full evidence pending; excluded from charts.`));
      }
      root.prepend(pending);
    }
    if (catalog.execution?.status === "failed") {
      const failures = catalog.execution.runs.filter(r => r.status !== "completed"), details = node("details");
      details.append(node("summary", `Experiment failed · ${failures.length}/${catalog.execution.runs.length} runs unsuccessful`));
      for (const r of failures) details.append(node("p", `Seed ${r.seed} · ${r.arm} · ${r.status} · ${r.error || "No error recorded"} · ${r.run_id}`));
      root.prepend(details);
    }
    for (const m of catalog.metrics) choice.append(new Option(m.label, m.key));
    status.textContent = catalog.run_count ? `${catalog.run_count} recorded runs. Select a metric to overlay each run. Structured, nonnumeric results remain in run details.` : "No run results were imported. Charts require recorded run evidence.";
    choice.disabled = !catalog.metrics.length;
    async function load() {
      const request = ++generation;
      controller?.abort();
      const abort = controller = new AbortController();
      const active = () => current() && request === generation && !abort.signal.aborted;
      const metric = catalog.metrics.find(m => m.key === choice.value);
      const ids = catalog.run_ids || [null];
      data = {series: []};
      progressText = `Loading metric across runs · 0/${catalog.run_count} loaded…`;
      status.textContent = progressText; plot.replaceChildren(); list.replaceChildren();checks.clear();
      try {
        await loadChartRuns(ids, run_id => api(`/experiments/${id}/charts?${query({metric_key: metric.key,
          points: Math.min(200, state.context.limits.max_points), run_id, revision: catalog.revision, summary: metric.summary || false})}`, {signal: abort.signal}), response => {
        data.series.push(...response.data.series);
        data.series.sort((a,b) => ids.indexOf(a.run_id) - ids.indexOf(b.run_id));
        response.data.series.forEach(s => {
          if(!colors.has(s.run_id))colors.set(s.run_id,`hsl(${Math.max(0, ids.indexOf(s.run_id)) * 137.508 % 360} 65% 36%)`);
          const identity=`${s.name} · seed ${s.seed} · ${s.arm} · ${s.run_id} · ${s.status}`;
          const check = node("input"); check.type = "checkbox";check.setAttribute("aria-label",`Show ${identity}`);checks.set(s.run_id,check);
          const item = node("label"), swatch=node("span",undefined,"run-swatch"),text=node("span",runLabel(s));
          swatch.style.background=colors.get(s.run_id);swatch.setAttribute("aria-hidden","true");
          item.title=identity;item.dataset.search=identity.toLowerCase();
          if(s.status!=="completed")text.append(node("small",s.status));
          item.append(check,swatch,text);list.append(item);
          check.onchange = () => {check.checked ? hidden.delete(s.run_id) : hidden.add(s.run_id); draw();};
        });
        filter();
        progressText = `Loading metric across runs · ${data.series.length}/${catalog.run_count} loaded…`;
        draw();
        }, active);
        if (active()) { progressText = ""; draw(); }
      } catch (error) {
        abort.abort();
        if (current() && request === generation) {
          progressText = `Could not load all charts (${data.series.length}/${catalog.run_count} loaded): ${error.message}`;
          draw();
        }
      }
    }
    function draw() {
      plot.replaceChildren();
      const groups = new Map(), missing = [];
      data.series.forEach(s => {
        checks.get(s.run_id).checked=!hidden.has(s.run_id);
        if (hidden.has(s.run_id)) return;
        if (s.availability !== "available" || !s.points.length) {missing.push(`${runLabel(s)}: ${s.reason || "No recorded points"}`); return;}
        if (!groups.has(s.group)) groups.set(s.group, []);
        groups.get(s.group).push({...s, color:colors.get(s.run_id)});
      });
      const count=data.series.filter(s=>!hidden.has(s.run_id)).length;
      legendTitle.textContent=`Runs · ${count} of ${data.series.length} shown`;
      status.textContent = progressText || (groups.size>1?`${groups.size} plots · incompatible definitions shown separately. Missing values are gaps, not zeros.`:"Missing values are gaps, not zeros.");
      if(!count)plot.append(node("p","No runs selected. Choose a run or Show all to display the chart.","empty"));
      for (const rawValues of groups.values()) {
        const axes=rawValues.map(s=>decisionAxis(s.decision_axis,s.horizon||s.points.at(-1).time_us,axisChoice.value));
        const indexedRounds=axisChoice.value==="steps"&&rawValues.every(s=>s.points.every(p=>Number.isSafeInteger(p.round_index)&&p.round_index>=0));
        const rounds=indexedRounds||axes.every(axis=>axis.enabled);
        const values=rawValues.map((s,i)=>({...s,points:s.points.map(p=>({...p,
          position:indexedRounds?BigInt(p.round_index+1)*1000000n:rounds?axes[i].position(p.time_us):BigInt(p.time_us),
          axisLabel:indexedRounds?`Round ${p.round_index+1}`:rounds?axes[i].label(p.time_us,seconds):seconds(p.time_us,s.horizon||s.points.at(-1).time_us)}))}));
        const box = node("section"), definition = values[0].definition, units = definition.display_units || definition.units, divisor = definition.display_divisor || 1;
        const arms=[...new Set(values.map(s=>s.arm||s.name||"Unnamed arm"))];
        const title=`${arms.join(" / ")} · ${values.length} ${values.length===1?"run":"runs"}`;
        const localLegend=node("ul",undefined,"chart-run-labels");localLegend.setAttribute("aria-label",`Runs in ${title}`);
        for(const s of values){
          const item=node("li"),swatch=node("span",undefined,"run-swatch");swatch.style.background=s.color;swatch.setAttribute("aria-hidden","true");
          item.append(swatch,node("span",`${runLabel(s)} · ${s.run_id.slice(0,8)}`));localLegend.append(item);
        }
        box.append(node("h4",title),node("p","Each line is one recorded run. Colors identify runs, not individual agents.","muted"),localLegend);
        const pts = values.flatMap(s => s.points), numeric = pts.filter(p => p.value != null && Number.isFinite(Number(p.value)/divisor));
        if (!numeric.length) {plot.append(node("p", "No numeric measurements in this group.")); continue;}
        const loT = pts.reduce((a,p) => p.position<a?p.position:a, pts[0].position);
        const hiT = pts.reduce((a,p) => p.position>a?p.position:a, loT);
        const ys = numeric.map(p => Number(p.value)/divisor), loY = Math.min(...ys), hiY = Math.max(...ys);
        if (!Number.isFinite(hiY-loY)) {plot.append(node("p", "Values exceed browser plotting range.")); continue;}
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); svg.setAttribute("viewBox", "0 0 800 280"); svg.setAttribute("role", "group"); svg.setAttribute("aria-label", `${title} · ${choice.value} · ${units}`);
        const mark = (tag, attrs, text) => {const e=document.createElementNS(svg.namespaceURI,tag); for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v); if(text!=null)e.textContent=text; svg.append(e); return e;};
        const x=p=>90+Number((p.position-loT)*660000n/(hiT-loT||1n))/1000;
        const y=p=>220-(Number(p.value)/divisor-loY)/(hiY-loY||1)*180;
        for (const v of new Set([loY,(loY+hiY)/2,hiY])) {const yy=y({value:v*divisor}); mark("line",{x1:90,x2:750,y1:yy,y2:yy,stroke:"#dce3ec"}); mark("text",{x:80,y:yy+4,"text-anchor":"end","font-size":12},formatNumber(v));}
        mark("text",{x:90,y:20,"font-size":13},units);
        mark("text",{x:90,y:250,"font-size":13},pts.find(p=>p.position===loT).axisLabel);
        mark("text",{x:750,y:250,"text-anchor":"end","font-size":13},pts.find(p=>p.position===hiT).axisLabel);
        const tooltip = q.chartTooltip(box);
        for (const s of values) {
          let segment=[];
          const flush=()=>{if(segment.length>1)mark("polyline",{points:segment.map(p=>`${x(p)},${y(p)}`).join(" "),fill:"none",stroke:s.color,"stroke-width":2,"data-run-id":s.run_id});segment=[];};
          for(const p of s.points){if(p.value==null){flush();continue;} segment.push(p);
            const dot=mark("circle",{cx:x(p),cy:y(p),r:3,fill:s.color,tabindex:0,"data-run-id":s.run_id});
            const info=[runLabel(s),`Run: ${s.run_id}`,`Seed ${s.seed} · ${s.arm} · ${s.status}`,`${rounds?"Round":"Time"}: ${p.axisLabel}`,`Recorded time: ${seconds(p.time_us,s.horizon||s.points.at(-1).time_us)}`,`Value: ${formatNumber(Number(p.value)/divisor)} ${units}`,`${s.returned_count}/${s.original_count} points · ${s.method}`,p.explanation||""];
            dot.setAttribute("aria-label",info.slice(0,6).join(" · ")); tooltip(dot,info);
          } flush();
        }
        box.append(svg);
        if(values[0].method === "final-summary")box.append(node("p","Final summary values shown at each run’s planned horizon; these are not time-series observations.","muted"));
        plot.append(box);
      }
      for(const text of missing)plot.append(node("p",text,"muted"));
    }
    choice.onchange=load;
    if (catalog.metrics.length) await load();
  };
}
