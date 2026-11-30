"use strict";
export default function register(q, panels) {
  const {node, api, query, state, seconds} = q;
  panels.mountExperimentCharts = async (root, id, current) => {
    root.append(node("h3", "Charts across runs"));
    const status = node("p", "Loading recorded metrics…"), choice = node("select"), plot = node("div"), legend = node("div", undefined, "activity-controls");
    choice.setAttribute("aria-label", "Experiment metric");
    const label = node("label", "Metric"); label.append(choice);
    root.append(status, label, legend, plot);
    let generation = 0, data = null;
    const hidden = new Set();
    const catalog = (await api(`/experiments/${id}/charts`)).data;
    if (!current()) return;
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
      status.textContent = "Loading metric across all runs…"; plot.replaceChildren(); legend.replaceChildren();
      try {
        const response = await api(`/experiments/${id}/charts?${query({metric_key: choice.value, points: Math.min(200, state.context.limits.max_points)})}`);
        if (!current() || request !== generation) return;
        data = response.data; hidden.clear();
        data.series.forEach((s, i) => {
          const check = node("input"); check.type = "checkbox"; check.checked = true;
          const item = node("label", `${s.name} · seed ${s.seed} · ${s.arm} · ${s.run_id.slice(0,8)} · ${s.status}`);
          item.style.color = `hsl(${i * 137.508 % 360} 65% 36%)`; item.prepend(check); legend.append(item);
          check.onchange = () => {check.checked ? hidden.delete(s.run_id) : hidden.add(s.run_id); draw();};
        });
        draw();
      } catch (error) {if (current() && request === generation) status.textContent = `Could not load charts: ${error.message}`;}
    }
    function draw() {
      plot.replaceChildren();
      const groups = new Map(), missing = [];
      data.series.forEach((s, i) => {
        if (hidden.has(s.run_id)) return;
        if (s.availability !== "available" || !s.points.length) {missing.push(`${s.name}: ${s.reason || "No recorded points"}`); return;}
        if (!groups.has(s.group)) groups.set(s.group, []);
        groups.get(s.group).push({...s, color:`hsl(${i * 137.508 % 360} 65% 36%)`});
      });
      status.textContent = `${data.series.length - hidden.size} runs selected · ${groups.size} compatible metric groups. Different definitions/scopes are plotted separately. Missing values are gaps, not zeros.`;
      for (const values of groups.values()) {
        const box = node("section"), definition = values[0].definition, units = definition.display_units || definition.units, divisor = definition.display_divisor || 1;
        const pts = values.flatMap(s => s.points), numeric = pts.filter(p => p.value != null && Number.isFinite(Number(p.value)/divisor));
        if (!numeric.length) {plot.append(node("p", "No numeric measurements in this group.")); continue;}
        const loT = pts.reduce((a,p) => BigInt(p.time_us)<a?BigInt(p.time_us):a, BigInt(pts[0].time_us));
        const hiT = pts.reduce((a,p) => BigInt(p.time_us)>a?BigInt(p.time_us):a, loT);
        const ys = numeric.map(p => Number(p.value)/divisor), loY = Math.min(...ys), hiY = Math.max(...ys);
        if (!Number.isFinite(hiY-loY)) {plot.append(node("p", "Values exceed browser plotting range.")); continue;}
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); svg.setAttribute("viewBox", "0 0 800 280"); svg.setAttribute("role", "group"); svg.setAttribute("aria-label", `Experiment ${choice.value} · ${units}`);
        const mark = (tag, attrs, text) => {const e=document.createElementNS(svg.namespaceURI,tag); for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v); if(text!=null)e.textContent=text; svg.append(e); return e;};
        const x=p=>90+Number((BigInt(p.time_us)-loT)*660000n/(hiT-loT||1n))/1000;
        const y=p=>220-(Number(p.value)/divisor-loY)/(hiY-loY||1)*180;
        for (const v of new Set([loY,(loY+hiY)/2,hiY])) {const yy=y({value:v*divisor}); mark("line",{x1:90,x2:750,y1:yy,y2:yy,stroke:"#dce3ec"}); mark("text",{x:80,y:yy+4,"text-anchor":"end","font-size":12},Number(v.toPrecision(5)));}
        mark("text",{x:90,y:20,"font-size":13},units);
        mark("text",{x:90,y:250,"font-size":13},seconds(String(loT),String(hiT)));
        mark("text",{x:750,y:250,"text-anchor":"end","font-size":13},seconds(String(hiT),String(hiT)));
        const tooltip = q.chartTooltip(box);
        for (const s of values) {
          let segment=[];
          const flush=()=>{if(segment.length>1)mark("polyline",{points:segment.map(p=>`${x(p)},${y(p)}`).join(" "),fill:"none",stroke:s.color,"stroke-width":2,"data-run-id":s.run_id});segment=[];};
          for(const p of s.points){if(p.value==null){flush();continue;} segment.push(p);
            const dot=mark("circle",{cx:x(p),cy:y(p),r:3,fill:s.color,tabindex:0,"data-run-id":s.run_id});
            const info=[s.name,`Run: ${s.run_id}`,`Seed ${s.seed} · ${s.arm} · ${s.status}`,`Time: ${seconds(p.time_us,String(hiT))}`,`Value: ${Number(p.value)/divisor} ${units}`,`${s.returned_count}/${s.original_count} points · ${s.method}`,p.explanation||""];
            dot.setAttribute("aria-label",info.slice(0,5).join(" · ")); tooltip(dot,info);
          } flush();
        }
        box.append(svg,node("p", values[0].method === "final-summary" ? "Final summary values shown at each run’s planned horizon; these are not time-series observations." : "Recorded simulation time. Lines connect available samples; hover or focus a point for run identity and exact value.","muted")); plot.append(box);
      }
      for(const text of missing)plot.append(node("p",text,"muted"));
    }
    choice.onchange=load;
    if (catalog.metrics.length) await load();
  };
}
