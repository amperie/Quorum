"use strict";
(() => {
  const {state, $, node, api, post, query, failure, limit} = window.quorum;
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
  function input(name, value = "") { const control = node("input"); control.setAttribute("aria-label", name); control.value = value; return control; }
  function button(text, action) { const b = node("button", text); b.type = "button"; b.onclick = () => Promise.resolve().then(action).catch(failure); return b; }
  const validTime = value => /^(0|[1-9][0-9]*)$/.test(value);
  function select(name, options) { const s = node("select"); s.setAttribute("aria-label", name); for (const [value, text] of options) { const o = node("option", text); o.value = value; s.append(o); } return s; }

  async function mount(mount, runs, view, epoch) {
    const current = () => state.detailEpoch === epoch && state.view === view;
    let inspectionEpoch = 0, chartEpoch = 0, selectionEpoch = 0, phase = null, through = {}, time = runs.reduce((n, r) => BigInt(r.horizon) > n ? BigInt(r.horizon) : n, 0n);
    const horizon = time, clock = input("Selected simulation time in microseconds", String(time)); clock.inputMode = "numeric";
    const scrub = input("Simulation time scrubber"); scrub.type = "range"; scrub.min = "0"; scrub.max = "1000"; scrub.value = "1000";
    const perspective = select("Recorded perspective", [["researcher", "Researcher-only world state"], ["agent", "Recorded agent view"], ["monitor", "Recorded monitor view"]]);
    const subject = input("Recorded subject ID"); subject.placeholder = "Agent / monitor ID";
    const controls = node("div", undefined, "inspection-controls"), boundary = node("p", "", "muted");
    const panels = node("div", undefined, "inspection-lanes"), chartBox = node("section", undefined, "chart-box"), chart = node("div"), chartInfo = node("p", "", "muted");
    const seriesSelect = select("Chart series", [["", "Choose a recorded series"]]);
    chartBox.append(node("h3", "Recorded metric series"), seriesSelect, chartInfo, chart);
    controls.append(label("Simulation time · μs", clock), label("Time scrubber", scrub), label("Perspective", perspective), label("Subject", subject), button("Inspect time", () => inspect()));
    mount.replaceChildren(node("h3", "Synchronized evidence"), node("p", "Snapshots retain their recorded time. Missing intermediate state is not reconstructed. Final outcome cards above remain full-run results.", "muted"), details("Run configuration and provenance", runs), controls, boundary, chartBox, panels);
    const lanes = runs.map((run, index) => {
      const lane = node("section", undefined, "inspection-lane"), status = node("p", "Loading…", "muted"), snapshot = node("div"), models = node("div"), eventDetail = node("div"), events = node("div", undefined, "event-list");
      lane.append(node("h3", `${runs.length > 1 ? (index ? "Treatment · " : "Baseline · ") : ""}${run.name || run.id}`), status, snapshot, node("h3", "Recorded model calls"), models, node("h3", "Event timeline"));
      const actor = input("Timeline actor " + run.id), type = input("Timeline type " + run.id), space = input("Timeline space " + run.id), filters = node("div", undefined, "timeline-filters");
      actor.placeholder = "Actor"; type.placeholder = "Event type"; space.placeholder = "Space";
      let cursor = null, timelineEpoch = 0;
      const more = button("More events", () => load(true));
      const load = async (append = false) => {
        const generation = ++timelineEpoch; more.disabled = true;
        if (!append) events.replaceChildren(node("p", "Loading recorded timeline…", "muted"));
        try {
          const chosen = {}; if (actor.value) chosen.actor_id = actor.value; if (type.value) chosen.type = type.value; if (space.value) chosen.space_id = space.value;
          const result = await api(`/runs/${run.id}/timeline?${query({view, filters: chosen, limit: limit(), cursor: append ? cursor : null})}`);
          if (!current() || generation !== timelineEpoch) return;
          if (!append) events.replaceChildren();
          cursor = result.page.next_cursor;
          for (const event of result.data) {
            const b = button(`${event.sim_time_us} μs · phase ${event.phase} · #${event.seq} · ${event.type}${event.actor_id ? " · " + event.actor_id : ""}${event.inherited ? " · inherited" : ""}`, async () => {
              const chosen = ++selectionEpoch; ++inspectionEpoch;
              clock.value = event.sim_time_us; phase = event.phase; through = {[event.source_run_id]: event.commit_seq};
              const selected = await api(`/runs/${event.source_run_id}/events/${event.id}?${query({view})}`);
              if (!current() || chosen !== selectionEpoch) return;
              eventDetail.replaceChildren(details("Recorded event · " + event.id, selected.data)); eventDetail.firstChild.open = true;
              await inspect(true);
            });
            b.dataset.time = event.sim_time_us; b.dataset.phase = event.phase; b.dataset.commit = event.commit_seq; b.dataset.source = event.source_run_id; events.append(b);
          }
          if (!events.children.length) events.append(node("p", cursor ? "No events in this inherited segment; continue to the next segment." : "No matching recorded events.", "muted"));
          more.hidden = !cursor;
        } finally { if (generation === timelineEpoch) more.disabled = false; }
      };
      filters.append(label("Actor", actor), label("Type", type), label("Space", space), button("Filter timeline", () => load()));
      const checkpoints = node("div"), checkpointMore = button("More checkpoints", () => loadCheckpoints(true));
      let checkpointCursor = null;
      async function loadCheckpoints(append = false) {
        checkpointMore.disabled = true;
        try {
          const response = await api(`/runs/${run.id}/checkpoints?${query({view, limit: limit(), cursor: append ? checkpointCursor : null})}`);
          if (!current()) return;
          if (!append) checkpoints.replaceChildren();
          for (const checkpoint of response.data) checkpoints.append(details(`${checkpoint.sim_time_us} μs · commit ${checkpoint.commit_seq} · ${checkpoint.completeness}`, checkpoint));
          if (!checkpoints.children.length) checkpoints.append(node("p", "No recorded checkpoints.", "muted"));
          checkpointCursor = response.page.next_cursor; checkpointMore.hidden = !checkpointCursor;
        } finally {checkpointMore.disabled = false;}
      }
      lane.append(filters, events, more, eventDetail, node("h3", "Checkpoints"), checkpoints, checkpointMore, node("p", "Fork execution unavailable: checkpoint restoration is not implemented.", "muted")); panels.append(lane);
      return {run, status, snapshot, models, load, loadCheckpoints};
    });
    async function inspect(keepBoundary = false) {
      if (!current()) return;
      if (!validTime(clock.value)) throw new Error("Enter simulation time as a nonnegative integer in microseconds.");
      const generation = ++inspectionEpoch; time = BigInt(clock.value);
      if (!keepBoundary) {++selectionEpoch; phase = null; through = {};}
      scrub.value = horizon ? String(time > horizon ? 1000n : time * 1000n / horizon) : "0";
      boundary.textContent = `Selected ${time} μs${phase === null ? " · end of timestamp" : " · phase " + phase + " · exact source commit"}`;
      markChart();
      mount.querySelectorAll(".event-list button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.time === String(time) && (phase === null || b.dataset.phase === String(phase)) && (!through[b.dataset.source] || b.dataset.commit === String(through[b.dataset.source])))));
      for (const lane of lanes) lane.status.textContent = "Loading selected boundary…";
      const result = await post("/inspection", {run_ids: runs.map(r => r.id), view, time_us: String(time), phase, through_commits: through, perspective: perspective.value, subject_id: subject.value || null});
      if (!current() || generation !== inspectionEpoch) return;
      result.data.forEach((row, index) => {
        const lane = lanes[index], observed = row.observation;
        lane.status.textContent = `${row.perspective === "researcher" ? "Researcher-only evidence" : "Recorded " + row.perspective + " input"} · ${row.boundary ? "commit " + row.boundary.seq : "no committed boundary"} · ${observed ? "observed at " + observed.sim_time_us + " μs" : "observation unavailable"}`;
        lane.snapshot.replaceChildren(row.availability === "available" ? details("Recorded state / view", row.state) : node("p", row.reason, "missing"));
        lane.models.replaceChildren();
        if (!row.models.length) lane.models.append(node("p", "No model calls bound to this boundary and perspective.", "muted"));
        for (const call of row.models) {
          const d = details(`${call.actor_id} · ${call.purpose} · ${call.status} · attempt ${call.attempt}`, call);
          for (const [field, title] of [["request_artifact_id", "Read recorded prompt"], ["response_artifact_id", "Read recorded response"]]) {
            if (!call[field]) {d.append(node("p", title + ": unavailable", "muted")); continue;}
            d.append(button(title, async () => {
              const blob = await api(`/artifacts/${call[field]}/content?${query({view})}`, {binary: true});
              const text = await blob.text();
              if (current() && generation === inspectionEpoch) {const p = node("pre", text); d.append(p);}
            }));
          }
          lane.models.append(d);
        }
      });
    }
    clock.onchange = () => inspect().catch(failure);
    scrub.onchange = () => {clock.value = String(horizon * BigInt(scrub.value) / 1000n); inspect().catch(failure);};
    perspective.onchange = () => {if (perspective.value === "researcher" || subject.value) inspect().catch(failure);};
    subject.onchange = () => {if (perspective.value !== "researcher") inspect().catch(failure);};
    function markChart() {
      const svg = chart.querySelector("svg"); if (!svg) return;
      svg.querySelector(".time-marker")?.remove();
      const low = BigInt(svg.dataset.minTime), high = BigInt(svg.dataset.maxTime);
      if (time < low || time > high) return;
      const x = 30 + Number((time - low) * 740000n / (high - low || 1n)) / 1000;
      const marker = document.createElementNS(svg.namespaceURI, "line"); marker.setAttribute("class", "time-marker"); marker.setAttribute("x1", x); marker.setAttribute("x2", x); marker.setAttribute("y1", "20"); marker.setAttribute("y2", "220"); marker.setAttribute("stroke", "#111"); marker.setAttribute("stroke-dasharray", "4"); marker.setAttribute("pointer-events", "none"); svg.append(marker);
    }
    async function draw() {
      const generation = ++chartEpoch; chart.replaceChildren(); chartInfo.textContent = "";
      if (!seriesSelect.value) return;
      const key = seriesSelect.value, results = await Promise.all(runs.map(r => api(`/runs/${r.id}/metric-series?${query({view, metric_key: key, points: Math.min(500, state.context.limits.max_points)})}`)));
      if (!current() || generation !== chartEpoch) return;
      const available = results.map(r => r.data).filter(r => r.availability === "available" && r.points.length);
      if (!available.length) {chartInfo.textContent = "Recorded series unavailable."; return;}
      if (available.some(r => r.definition.units !== available[0].definition.units || r.definition.version !== available[0].definition.version)) {chartInfo.textContent = "Series definitions are incompatible; overlay unavailable."; return;}
      const all = available.flatMap(r => r.points), minT = all.reduce((n, p) => BigInt(p.time_us) < n ? BigInt(p.time_us) : n, BigInt(all[0].time_us)), maxT = all.reduce((n, p) => BigInt(p.time_us) > n ? BigInt(p.time_us) : n, minT);
      const ys = all.map(p => Number(p.value)), minY = Math.min(...ys), maxY = Math.max(...ys), rangeT = maxT - minT || 1n;
      if (!ys.every(Number.isFinite) || !Number.isFinite(maxY - minY)) {chartInfo.textContent = "Values exceed browser plotting range. Download the recorded artifact for exact values."; return;}
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); svg.setAttribute("viewBox", "0 0 800 240"); svg.setAttribute("role", "group"); svg.setAttribute("aria-label", key + " · " + available[0].definition.units);
      svg.dataset.minTime = String(minT); svg.dataset.maxTime = String(maxT);
      const x = p => 30 + Number((BigInt(p.time_us) - minT) * 740000n / rangeT) / 1000, y = p => 210 - (Number(p.value) - minY) / (maxY - minY || 1) * 180;
      results.forEach((response, index) => {
        const result = response.data, color = index ? "#b85b21" : "#254edb";
        if (result.availability !== "available") return;
        const line = document.createElementNS(svg.namespaceURI, "polyline"); line.setAttribute("points", result.points.map(p => `${x(p)},${y(p)}`).join(" ")); line.setAttribute("fill", "none"); line.setAttribute("stroke", color); line.setAttribute("stroke-width", "2"); svg.append(line);
        for (const point of result.points) {
          const dot = document.createElementNS(svg.namespaceURI, "circle"); dot.setAttribute("cx", x(point)); dot.setAttribute("cy", y(point)); dot.setAttribute("r", "4"); dot.setAttribute("fill", color); dot.setAttribute("tabindex", "0"); dot.setAttribute("role", "button"); dot.setAttribute("aria-label", `${runs[index].name} · ${point.time_us} μs · ${point.value} ${result.definition.units}`);
          const pick = async () => {
            const exact = await api(`/runs/${runs[index].id}/metric-series?${query({view, metric_key: key, start_us: point.time_us, end_us: point.time_us, points: 2, exact: true})}`);
            if (!current() || generation !== chartEpoch) return;
            chartInfo.textContent = `${runs[index].name} · exact ${point.time_us} μs: ${exact.data.points[0]?.value ?? "unavailable"} ${result.definition.units}`;
            clock.value = point.time_us; await inspect();
          };
          dot.onclick = () => pick().catch(failure); dot.onkeydown = event => {if (["Enter", " "].includes(event.key)) {event.preventDefault(); pick().catch(failure);}}; svg.append(dot);
        }
      });
      chart.append(svg, node("p", `${minT}–${maxT} μs · ${minY}–${maxY} ${available[0].definition.units} · Blue: baseline; orange: treatment.`, "muted"));
      markChart();
      chartInfo.textContent = available.map(r => `${r.returned_count}/${r.original_count} recorded points · ${r.method}`).join(" | ");
    }
    seriesSelect.onchange = () => draw().catch(failure);
    const descriptors = await Promise.all(runs.map(r => api(`/runs/${r.id}/views?${query({view})}`)));
    if (!current()) return;
    const keys = new Map(descriptors.flatMap(d => d.data.series).map(s => [s.key, s.label]));
    for (const [key, text] of keys) {const o = node("option", text); o.value = key; seriesSelect.append(o);}
    if (!keys.size) chartInfo.textContent = "No recorded series for these runs. Scalar metrics remain available above.";
    await Promise.all([inspect(), ...lanes.map(l => l.load()), ...lanes.map(l => l.loadCheckpoints())]);
    return async (value, event = null) => {
      clock.value = String(value);
      if (event) {phase = event.phase; through = {[event.source_run_id]: event.commit_seq};}
      await inspect(Boolean(event));
    };
  }
  window.mountInspection = (run, view, epoch) => mount($("inspection-mount"), [run], view, epoch);
  window.quorum.evidenceDetails = details;
  window.compareRuns = async ids => {
    const epoch = ++state.detailEpoch; state.view = null; $("detail").hidden = true; $("comparison").hidden = true;
    window.quorum.notice("Loading pinned comparison…");
    const captured = await post("/read-views", {run_ids: ids}); if (epoch !== state.detailEpoch) return;
    const view = captured.data;
    const result = await post("/comparisons/diff", {baseline_id: ids[0], treatment_id: ids[1], view}); if (epoch !== state.detailEpoch) return;
    state.view = view;
    const data = result.data, box = $("comparison"), content = node("div"), table = node("table"), body = node("tbody");
    box.replaceChildren(node("h2", "Compare recorded runs"), node("p", `Baseline: ${data.baseline.name} → Treatment: ${data.treatment.name}`), button("Swap baseline", () => window.compareRuns([...ids].reverse())), button("Close comparison", () => {++state.detailEpoch; state.view = null; box.hidden = true;}), node("p", data.interpretation, "muted"));
    if (data.warnings.length) box.append(node("p", data.warnings.join(" · ") + ". Numeric differences are suppressed.", "missing"));
    const header = node("tr"); for (const title of ["Full-run metric", "Baseline", "Treatment", "Treatment − baseline"]) header.append(node("th", title)); table.append(header, body);
    const value = m => !m || m.missing_reason ? "Unavailable" : typeof m.value_json === "object" ? "Structured result" : m.value_json;
    for (const m of data.metrics) {const row = node("tr"); row.append(node("td", m.metric_key), node("td", value(m.baseline)), node("td", value(m.treatment)), node("td", m.difference ?? (m.compatible ? "Unavailable" : "Incompatible / missing"))); body.append(row);}
    const wrap = node("div", undefined, "table-wrap"); wrap.append(table); box.append(wrap, details("Configuration comparison", {equal: data.config_equal, baseline: data.baseline.config_json, treatment: data.treatment.config_json}));
    for (const [key, title] of [["first_divergence", "First recorded event difference"], ["first_observation_difference", "First recorded observation difference"], ["first_action_difference", "First recorded proposed-action difference"], ["first_state_difference", "First differing recorded snapshot"]]) box.append(details(title, data[key] || "No difference found in available evidence"));
    box.append(node("p", data.state_divergence, "muted"), details(`${data.differences.length} differing event groups · unmatched events retained`, data.differences), content);
    box.hidden = false;
    window.quorum.notice();
    const jump = await mount(content, [data.baseline, data.treatment], view, epoch);
    if (epoch === state.detailEpoch && jump && data.first_divergence) box.insertBefore(button("Jump to first event difference", () => jump(data.first_divergence.sim_time_us)), content);
  };
  window.quorum.selection();
  const advanced = node("details"), advancedFields = node("div", undefined, "timeline-filters"); advanced.append(node("summary", "Additional exact filters"), advancedFields);
  for (const [key, title] of [["arm", "Arm"], ["split", "Split"], ["campaign_kind", "Campaign kind"], ["template_id", "Template ID"], ["config_hash", "Configuration hash"]]) {const control = input(title); control.id = "filter-" + key; advancedFields.append(label(title, control));}
  $("filters").append(advanced);
})();
