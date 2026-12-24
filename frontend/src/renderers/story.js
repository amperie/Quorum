"use strict";
import { formatNumber, formatOutcome } from "../format";
export default function register(q, panels) {
  const {state, $, node, api, post, query, failure, limit} = q;
  let epoch = 0, loadedKey = null, activeExperiment = null;
  const number = value => typeof value === "number" && Number.isFinite(value) ? formatNumber(value) : typeof value === "string" && /^-?\d+$/.test(value) ? value : "Unavailable";
  const action = (text, fn) => {const b = node("button", text); b.type = "button"; b.onclick = () => Promise.resolve().then(fn).catch(failure); return b;};
  function card(title, text) {const box = node("section", undefined, "story-card"); box.append(node("h3", title), node("p", text)); return box;}
  async function open(experimentId, mounted = () => true) {
    const generation = ++epoch, current = () => mounted() && generation === epoch && state.experiment === experimentId;
    const root = $("story"); root.replaceChildren(); root.hidden = !experimentId;
    if (!experimentId) return;
    root.append(node("p", "Loading experiment explanation…", "muted"));
    const experiment = (await api(`/experiments/${experimentId}`)).data;
    if (!current()) return;
    const heading = node("div", undefined, "story-heading"), selector = node("select"), content = node("div");
    selector.setAttribute("aria-label", "Episode for explanation");
    let cursor = null, selection = 0;
    const more = action("More episodes", () => episodes(true));
    heading.append(node("div", "RECORDED EXPERIMENT · " + experiment.name, "eyebrow"), node("h2", "Understand this experiment"));
    const label = node("label", "Choose repetition (seed)"); label.append(selector);
    const overview=node("section",undefined,"story-card");
    const charts=node("section",undefined,"story-card");
    const resultTabs=node("nav",undefined,"workspace-tabs"),aggregate=node("div"),episode=node("div");
    resultTabs.setAttribute("aria-label","Result scope");
    aggregate.append(overview,charts);episode.append(label,more,content);
    let episodesLoaded=false,scopeChosen=state.page?.resultScope===1||state.page?.resultScope===0;
    for(const [index,title] of ["Across runs","One repetition"].entries())resultTabs.append(action(title,async()=>{
      scopeChosen=true;aggregate.hidden=index!==0;episode.hidden=index!==1;
      [...resultTabs.children].forEach((button,i)=>button.setAttribute("aria-pressed",String(i===index)));
      q.savePage({resultScope:index});
      if(index===1&&!episodesLoaded){episodesLoaded=true;try{await episodes();}catch(error){episodesLoaded=false;throw error;}}
    }));
    episode.hidden=true;resultTabs.firstChild.setAttribute("aria-pressed","true");
    root.replaceChildren(heading,resultTabs,aggregate,episode);
    panels.mountExperimentCharts(charts,experimentId,current).catch(error=>{if(current())charts.append(node("p",`Could not load experiment charts: ${error.message}`));});
    panels.mountExperimentOverview(overview,experimentId,current).then(data=>{if(current()&&!scopeChosen&&data?.artifact_story&&!data.metrics.length)resultTabs.children[1].click();}).catch(error=>{if(current()){overview.replaceChildren(node("p",`Could not summarize this experiment: ${error.message}`));failure(error);}});
    async function episodes(append = false) {
      more.disabled = true;
      try {
      const result = await api(`/experiments/${experimentId}/episodes?${query({limit: limit(), cursor: append ? cursor : null})}`);
      if (!current()) return;
      if (!append) selector.replaceChildren();
      for (const ep of result.data) {const option = node("option", `${ep.episode_key} · seed ${ep.seed}`); option.value = ep.id; selector.append(option);}
      cursor = result.page.next_cursor; more.hidden = !cursor;
      label.hidden=selector.options.length<=1&&!cursor;
      if (!append && selector.value) await explain();
      else if (!selector.value) content.replaceChildren(node("p", "No recorded episodes yet. Live runs publish their evidence after ingestion.", "muted"));
      } finally {more.disabled = false;}
    }
    async function explain() {
      const chosen = ++selection, episodeId = selector.value;
      const valid = () => current() && chosen === selection;
      const progress = node("p", "Finding runs for this episode…", "muted");
      content.replaceChildren(progress);
      try {
      let runs = [], next = null;
      do {
        const response = await api(`/runs?${query({filters: {experiment_id: experimentId, episode_id: episodeId}, limit: Math.min(20, limit()), cursor: next})}`);
        if (!valid()) return;
        runs.push(...response.data); next = response.page.next_cursor;
        if (runs.length > 20 || runs.length === 20 && next) {content.replaceChildren(node("p", "This episode exceeds the 20-run inspection limit. Open Runs and filter to inspect a smaller selection.", "missing")); return;}
      } while (next);
      if (!runs.length) {content.replaceChildren(node("p", "No runs have been published for this episode yet.", "muted")); return;}
      progress.textContent = "Pinning a consistent view of the recorded runs…";
      const view = (await post("/read-views", {run_ids: runs.map(r => r.id), include_ancestors: true})).data;
      if (!valid()) return;
      progress.textContent = "Reading recorded metrics and building the summary…";
      const data = (await post("/experiment-summary", {run_ids: runs.map(r => r.id), view})).data;
      if (!valid()) return;
      heading.querySelector("h2").textContent = data.title;
      render(content, data, runs, view, valid);
      } catch (error) {
        if (!valid()) return;
        content.replaceChildren(card("Experiment summary could not load", `${progress.textContent} ${error.message}`), action("Retry experiment summary", explain));
        failure(error);
      }
    }
    selector.onchange = () => {const expected = selection + 1; explain().catch(error => {if (current() && expected === selection) failure(error);});};
    if(state.page?.resultScope===1)resultTabs.children[1].click();
  }
  function render(root, data, runs, view, current) {
    root.replaceChildren();
    const tabs = node("nav", undefined, "story-tabs"), results = node("div"), timeline = node("div"), evidence = node("div");
    const panes = [results, timeline, evidence]; let timelineLoaded = false;
    const labels = ["Results explained", "What happened", "Evidence & technical details"];
    labels.forEach((label, index) => tabs.append(action(label, async () => {
      q.savePage({storyTab:index});
      panes.forEach((p,i) => p.hidden = i !== index);
      [...tabs.children].forEach((b,i) => {b.classList.toggle("active",i === index); b.setAttribute("aria-pressed",String(i === index));});
      if (index === 1 && !timelineLoaded) {
        timelineLoaded = true;
        try { if (panels.mountStoryTimeline) await panels.mountStoryTimeline(timeline, runs, view, current, data.conditions || runs.map(r => ({run_id:r.id,label:data.presentation?.conditions.find(c => c.key === r.arm)?.label || r.name})), data.presentation?.event_labels || {});
        else timeline.append(node("p", "Open a run below to inspect its recorded event timeline."));
        } catch (error) {timelineLoaded = false; throw error;}
      }
    })));
    panes.forEach((p,i) => p.hidden = i !== 0); tabs.firstChild.classList.add("active");
    root.append(tabs, ...panes);
    if([1,2].includes(state.page?.storyTab))tabs.children[state.page.storyTab].click();
    if (!data.supported) {
      results.append(card("Automatic comparison unavailable", data.reason));
      if (data.question) results.append(node("p", data.question));
      for (const run of runs) {
        const condition = data.presentation?.conditions.find(c => c.key === run.arm);
        const box = card(condition?.label || run.name || "Recorded run", condition?.description || `Recorded status: ${run.status}`);
        for (const outcome of data.outcomes?.[run.id] || []) box.append(node("p", `${outcome.label}: ${formatOutcome(outcome, run)} · ${outcome.scope}`));
        box.append(action("Inspect run", () => q.openRun(run.id, view)));
        results.append(box);
      }
    }
    else {
      results.append(node("p", data.question, "story-intro"), node("p", "This comparison uses the selected repetition. Run-browser filters do not change this summary.", "muted"));
      const headline = card("What these recorded results show", data.pairs[0]?.statement || "No supported comparison."); headline.classList.add("story-finding");
      headline.append(node("p", data.pairs[1]?.statement || ""), node("p", data.limitations[0], "muted")); results.append(headline);
      const deltas = node("div", undefined, "story-stats");
      for (const pair of data.pairs.slice(0,3)) {
        const box = card(pair.label, pair.delta === null ? pair.reason : `${pair.delta > 0 ? "+" : ""}${number(pair.delta)} ${data.metric_units}`);
        box.append(node("small", data.comparison_description)); deltas.append(box);
      }
      results.append(deltas);
      const columns = node("div", undefined, "story-columns"), chart = card(data.metric_title, data.metric), quality = card("How to interpret this evidence", "Recorded completeness does not establish scientific validity.");
      const max = Math.max(1, ...data.conditions.filter(c => c.available).map(c => c.value));
      const signed = data.conditions.some(c => c.available && c.value < 0);
      for (const condition of data.conditions) {
        const row = node("div", undefined, "story-bar-row"), track = node("div", undefined, "story-track"), bar = node("div", undefined, "story-bar");
        bar.style.width = `${condition.available && condition.value >= 0 ? condition.value / max * 100 : 0}%`; track.hidden = signed; track.append(bar);
        row.append(node("span", condition.label), track, node("strong", condition.available ? number(condition.value) + " " + data.metric_units : "Unavailable")); chart.append(row);
      }
      chart.append(node("p", data.metric_note, "muted"));
      quality.append(node("p", data.completion_label), node("p", "Recorded execution: " + (data.execution_modes.join(", ") || "unknown")));
      if (data.execution_modes.some(m => m !== "live")) quality.append(node("p", data.execution_note, "missing"));
      for (const message of data.limitations.slice(1)) quality.append(node("p", message, "muted"));
      quality.append(node("p", data.replay, "muted")); columns.append(chart, quality); results.append(columns);
      const tableBox = card("What changed in each condition?", "Conditions describe experimental differences. Parent/child branches are shown separately in the recorded timeline."), wrap = node("div", undefined, "table-wrap"), table = node("table"), head = node("tr"), body = node("tbody");
      for (const text of ["Condition", "What changes", "Evidence", "Inspect"]) head.append(node("th", text)); table.append(head, body);
      for (const condition of data.conditions) {
        const row = node("tr"), evidenceCell = node("td", condition.measurement_note || condition.reason || "Recorded outcome"), controls = node("td");
        if (condition.run_id) controls.append(action("Open recorded run", () => q.openRun(condition.run_id, view)));
        row.append(node("td", condition.label), node("td", condition.description), evidenceCell, controls); body.append(row);
      }
      wrap.append(table); tableBox.append(wrap); results.append(tableBox);
    }
    evidence.append(card("Recorded evidence, not an inferred narrative", "Interpretations are supplied by the scenario pack from this episode’s recorded data. Configuration, model calls, timing and source downloads remain available in each run."));
    for (const run of runs) {
      const c = data.conditions?.find(c => c.run_id === run.id), box = card(c?.label || run.arm, `${run.status} · seed ${run.continuation_seed} · ${run.id}`);
      box.append(action("Inspect " + (c?.label || run.arm), () => q.openRun(run.id, view)));
      if (c?.artifact_id) box.append(action("Read source metrics", async () => {
        const blob = await api(`/artifacts/${c.artifact_id}/content?${query({view})}`, {binary:true});
        if (!current()) return;
        const url = URL.createObjectURL(blob), link = node("a"); link.href = url; link.download = (data.presentation?.summary_artifact || "recorded-metrics.json").replace(/[^a-zA-Z0-9_.-]/g, "_"); link.click(); setTimeout(() => URL.revokeObjectURL(url), 10000);
      }));
      evidence.append(box);
    }
  }

  panels.openStory = open;
}
