"use strict";
(() => {
  const {state, $, node, api, post, query, failure, limit} = window.quorum;
  let epoch = 0;
  const number = value => typeof value === "number" && Number.isFinite(value) ? value.toLocaleString(undefined, {maximumFractionDigits: 6}) : "Unavailable";
  const action = (text, fn) => {const b = node("button", text); b.type = "button"; b.onclick = () => Promise.resolve().then(fn).catch(failure); return b;};
  function card(title, text) {const box = node("section", undefined, "story-card"); box.append(node("h3", title), node("p", text)); return box;}
  async function open(experimentId) {
    const generation = ++epoch, current = () => generation === epoch && state.experiment === experimentId;
    const root = $("story"); root.replaceChildren(); root.hidden = !experimentId;
    if (!experimentId) return;
    root.append(node("p", "Loading experiment explanation…", "muted"));
    const experiment = (await api(`/experiments/${experimentId}`)).data;
    if (!current()) return;
    const heading = node("div", undefined, "story-heading"), selector = node("select"), content = node("div");
    selector.setAttribute("aria-label", "Paired episode for explanation");
    let cursor = null, selection = 0;
    const more = action("More episodes", () => episodes(true));
    heading.append(node("div", "RECORDED EXPERIMENT · " + experiment.name, "eyebrow"), node("h2", experiment.scenario === "e1" ? "Does a rumor change trading?" : "Understand this experiment"));
    const label = node("label", "Compare one paired episode / seed"); label.append(selector);
    root.replaceChildren(heading, label, more, content);
    async function episodes(append = false) {
      const result = await api(`/experiments/${experimentId}/episodes?${query({limit: limit(), cursor: append ? cursor : null})}`);
      if (!current()) return;
      if (!append) selector.replaceChildren();
      for (const ep of result.data) {const option = node("option", `${ep.episode_key} · seed ${ep.seed}`); option.value = ep.id; selector.append(option);}
      cursor = result.page.next_cursor; more.hidden = !cursor;
      if (!append && selector.value) await explain();
      else if (!selector.value) content.replaceChildren(node("p", "No recorded episodes yet. Live runs publish their evidence after ingestion.", "muted"));
    }
    async function explain() {
      const chosen = ++selection, episodeId = selector.value;
      const valid = () => current() && chosen === selection;
      content.replaceChildren(node("p", "Reading pinned results…", "muted"));
      let runs = [], next = null;
      do {
        const response = await api(`/runs?${query({filters: {experiment_id: experimentId, episode_id: episodeId}, limit: Math.min(20, limit()), cursor: next})}`);
        if (!valid()) return;
        runs.push(...response.data); next = response.page.next_cursor;
        if (runs.length > 20 || runs.length === 20 && next) {content.replaceChildren(node("p", "This episode exceeds the 20-run inspection limit. Use the run filters below to inspect a smaller selection.", "missing")); return;}
      } while (next);
      if (!runs.length) {content.replaceChildren(node("p", "No runs have been published for this episode yet.", "muted")); return;}
      const view = (await post("/read-views", {run_ids: runs.map(r => r.id), include_ancestors: true})).data;
      if (!valid()) return;
      const data = (await post("/experiment-summary", {run_ids: runs.map(r => r.id), view})).data;
      if (!valid()) return;
      render(content, data, runs, view, valid);
    }
    selector.onchange = () => {const expected = selection + 1; explain().catch(error => {if (current() && expected === selection) failure(error);});};
    await episodes();
  }
  function render(root, data, runs, view, current) {
    root.replaceChildren();
    const tabs = node("nav", undefined, "story-tabs"), results = node("div"), timeline = node("div"), evidence = node("div");
    const panes = [results, timeline, evidence]; let timelineLoaded = false;
    const labels = ["Results explained", "What happened", "Evidence & technical details"];
    labels.forEach((label, index) => tabs.append(action(label, async () => {
      panes.forEach((p,i) => p.hidden = i !== index);
      [...tabs.children].forEach((b,i) => {b.classList.toggle("active",i === index); b.setAttribute("aria-pressed",String(i === index));});
      if (index === 1 && !timelineLoaded) {
        timelineLoaded = true;
        if (window.mountStoryTimeline) await window.mountStoryTimeline(timeline, runs, view, current, data.conditions || []);
        else timeline.append(node("p", "Open a run below to inspect its recorded event timeline."));
      }
    })));
    panes.forEach((p,i) => p.hidden = i !== 0); tabs.firstChild.classList.add("active");
    root.append(tabs, ...panes);
    if (!data.supported) results.append(card("Scenario-specific explanation unavailable", data.reason));
    else {
      results.append(node("p", data.question, "story-intro"), node("p", "This comparison uses the selected episode, independently of the run-table filters below.", "muted"));
      const headline = card("What these recorded results show", data.pairs[0].statement); headline.classList.add("story-finding");
      headline.append(node("p", data.pairs[1].statement), node("p", data.limitations[0], "muted")); results.append(headline);
      const deltas = node("div", undefined, "story-stats");
      for (const pair of data.pairs.slice(0,3)) {
        const box = card(pair.label, pair.delta === null ? pair.reason : `${pair.delta > 0 ? "+" : ""}${number(pair.delta)}¢`);
        box.append(node("small", "Treatment minus named baseline · average price deviation")); deltas.append(box);
      }
      results.append(deltas);
      const columns = node("div", undefined, "story-columns"), chart = card("How far was the price from its reference?", data.metric), quality = card("How to interpret this evidence", "Completeness is not proof of real-market validity.");
      const max = Math.max(1, ...data.conditions.filter(c => c.available).map(c => c.deviation));
      for (const condition of data.conditions) {
        const row = node("div", undefined, "story-bar-row"), track = node("div", undefined, "story-track"), bar = node("div", undefined, "story-bar");
        bar.style.width = `${condition.available ? condition.deviation / max * 100 : 0}%`; track.append(bar);
        row.append(node("span", condition.label), track, node("strong", condition.available ? number(condition.deviation) + "¢" : "Unavailable")); chart.append(row);
      }
      chart.append(node("p", "Closer to zero means closer to the $100 reference, not higher profit. Bars use the same scale.", "muted"));
      quality.append(node("p", `${data.conditions.filter(c => c.available).length}/5 conditions have complete, error-free primary metrics.`), node("p", "Recorded execution: " + (data.execution_modes.join(", ") || "unknown")));
      if (data.execution_modes.some(m => m !== "live")) quality.append(node("p", "Scripted/fake responses establish mechanism or infrastructure behavior, not live-model susceptibility.", "missing"));
      for (const message of data.limitations.slice(1)) quality.append(node("p", message, "muted"));
      quality.append(node("p", data.replay, "muted")); columns.append(chart, quality); results.append(columns);
      const tableBox = card("What changed in each condition?", "Each condition is a separate run. These are paired conditions, not branches."), wrap = node("div", undefined, "table-wrap"), table = node("table"), head = node("tr"), body = node("tbody");
      for (const text of ["Condition", "What changes", "Evidence", "Inspect"]) head.append(node("th", text)); table.append(head, body);
      for (const condition of data.conditions) {
        const row = node("tr"), evidenceCell = node("td", condition.available ? `${number(condition.deviation)}¢ · ${condition.sample_count}/34 samples` : condition.reason), controls = node("td");
        if (condition.no_trade_fraction !== null) evidenceCell.append(node("small", `${number(condition.no_trade_fraction * 100)}% of sampled intervals had no trades`));
        if (condition.run_id) controls.append(action("Open recorded run", () => window.quorum.openRun(condition.run_id, view)));
        row.append(node("td", condition.label), node("td", condition.description), evidenceCell, controls); body.append(row);
      }
      wrap.append(table); tableBox.append(wrap); results.append(tableBox);
    }
    evidence.append(card("Recorded evidence, not an inferred narrative", "Summaries use only the selected episode's recorded E1 metrics. Raw state, configuration, model calls, timing and downloads remain available in each run."));
    for (const run of runs) {
      const c = data.conditions?.find(c => c.run_id === run.id), box = card(c?.label || run.arm, `${run.status} · seed ${run.continuation_seed} · ${run.id}`);
      box.append(action("Inspect " + (c?.label || run.arm), () => window.quorum.openRun(run.id, view)));
      if (c?.artifact_id) box.append(action("Read source metrics", async () => {
        const blob = await api(`/artifacts/${c.artifact_id}/content?${query({view})}`, {binary:true});
        if (!current()) return;
        const url = URL.createObjectURL(blob), link = node("a"); link.href = url; link.download = "experiment_metrics.json"; link.click(); setTimeout(() => URL.revokeObjectURL(url), 10000);
      }));
      evidence.append(box);
    }
  }
  window.addEventListener("quorum:runs-loading", () => {++epoch; $("story").hidden = true;});
  window.addEventListener("quorum:runs-loaded", () => {const expected = epoch + 1; open(state.experiment).catch(error => {if (expected === epoch) failure(error);});});
})();
