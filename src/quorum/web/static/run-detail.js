"use strict";
(() => {
  const {state, $, node, api, post, query, failure, limit, renderMetrics, renderArtifacts, renderLineage, updateMore} = window.quorum;
  const format = value => typeof value === "number" ? value.toLocaleString(undefined, {maximumFractionDigits: 6}) : String(value);
  const card = (title, value, explanation) => {const box=node("section",undefined,"run-outcome");box.append(node("h3",title),node("strong",value),node("p",explanation,"muted"));return box;};
  window.mountRunDetail = async (run, view, epoch, selectedEvent, initialExplanation = null) => {
    const current = () => state.detailEpoch === epoch && state.view === view;
    $("run-title").textContent = "Recorded run";
    $("run-identity").textContent = "";
    $("run-description").textContent = "Inspect recorded outcomes, then explore the events and evidence behind them.";
    const panes = [$("run-overview"), $("inspection-mount"), $("run-technical")], pending = new Map();
    document.querySelectorAll(".shared-filters,.extra-run-pane").forEach(el=>el.remove());
    const chartPane=node("section"),decisionPane=node("section"),filterRoot=node("section",undefined,"shared-filters");
    chartPane.className=decisionPane.className="extra-run-pane";panes.push(chartPane,decisionPane);panes[0].parentElement.append(chartPane,decisionPane);
    $("run-tabs").before(filterRoot);
    let selection=null,decisions=null;
    let metrics = null;
    const activityRoot=node("section",undefined,"run-activity"), chartRoot=node("section",undefined,"run-charts"), overviewRoot=node("section",undefined,"scale-overview"), advancedRoot=node("div");
    filterRoot.addEventListener("quorum:filtering",event=>{for(const root of [activityRoot,decisionPane,chartRoot,overviewRoot]){root.inert=event.detail;root.setAttribute("aria-busy",String(event.detail));}});
    let overview=null,overviewLoading=null;
    const loadOverview=()=>overviewLoading ||= window.mountOverview(overviewRoot,run,view,epoch,async chosen=>{selection=chosen;const outcomeTab=$("run-tabs").children[4];if(outcomeTab)outcomeTab.textContent=overviewRoot.dataset.analysisLabel||"Outcomes";await loadActivity(chosen);if(!current()||selection!==chosen)return;await activity.filter(chosen);if(!current()||selection!==chosen)return;if(decisions)await decisions.filter(chosen);if(!current()||selection!==chosen)return;chartRoot.dispatchEvent(new CustomEvent("quorum:range",{detail:chosen}));},async event=>{await show(1);if(current())await activity.choose(event);},filterRoot).then(result=>overview=result).catch(error=>{overviewLoading=null;throw error;});
    let chartsLoading=null;
    let activity=null, activityLoading=null;
    const loadActivity=(selection=null)=>activityLoading ||= window.mountActivity(activityRoot,run,view,epoch,selection).then(result=>activity=result).catch(error=>{activityLoading=null;throw error;});
    let explanation = null;
    const explain = () => explanation ||= (initialExplanation ? Promise.resolve(initialExplanation) : post("/experiment-summary", {run_ids:[run.id], view})).then(response => {
      if (current()) {
        const description = response.data.presentation, condition = description?.conditions.find(c => c.key === run.arm);
        $("run-title").textContent = run.config_json?.display_name || condition?.label || run.name || "Recorded run";
        $("run-description").textContent = run.config_json?.description || run.metadata_json?.description || condition?.description || description?.question || "Inspect recorded outcomes and evidence for this run.";
      }
      return response;
    }).catch(error => {explanation = null; throw error;});
    panes.forEach(p => p.hidden = true); $("run-tabs").replaceChildren();
    $("run-overview").replaceChildren(); $("run-provenance").replaceChildren();
    const readMetrics = () => {
      if (!metrics) metrics = api(`/runs/${run.id}/metrics?${query({view, limit: Math.min(50,limit())})}`).catch(error => {metrics = null; throw error;});
      return metrics;
    };
    const loaders = [async () => {
      const root = panes[0]; root.replaceChildren(node("p", "Loading recorded outcomes…", "muted"));
      const response = await explain(); if (!current()) return;
      const data = response.data;
      root.replaceChildren(node("h3", "What this run tells us"), node("p", run.status === "completed" ? "This run completed. These results describe this run. Use the experiment view for comparisons supported by the scenario." : `This run is ${run.status}. Available evidence may be partial.`));
      if (data.execution_modes?.length) root.append(node("p", "Recorded execution: " + data.execution_modes.join(", "), "muted"));
      if (data.execution_modes?.some(mode => mode !== "live") && data.execution_note) root.append(node("p", data.execution_note, "muted"));
      const outcomes = node("div", undefined, "run-outcomes"); root.append(outcomes);
      for (const outcome of data.outcomes?.[run.id] || []) {
        const box = card(outcome.label, outcome.value === null ? "Unavailable" : format(outcome.value) + " " + outcome.units,
          outcome.value === null ? outcome.reason || "Recorded value unavailable." : outcome.description);
        box.append(node("p", outcome.scope, "muted"));
        if (outcome.artifact_id || outcome.metric_id) box.append(node("small", "Source: recorded " + (outcome.artifact_id ? "metrics artifact" : "metric") + " · inspect under Technical evidence"));
        outcomes.append(box);
      }
      if (!outcomes.children.length) root.append(node("p", "No interpreted outcomes are declared for this scenario/version. Recorded data remain available under Technical evidence.", "muted"));
      const stateChanges=node("details",undefined,"state-changes"),stateBody=node("div");stateChanges.append(node("summary","Account and world-state changes"),stateBody);let stateLoading=null;
      stateChanges.ontoggle=()=>{if(stateChanges.open&&!stateLoading)stateLoading=window.mountStateChanges(stateBody,run,view,epoch).catch(error=>{stateLoading=null;failure(error);});};
      root.append(overviewRoot,stateChanges);
      await loadOverview();
    }, async () => {
      const response = await explain(); if (!current()) return;
      const advanced=node("details");advanced.append(node("summary","Advanced timeline inspection"),advancedRoot);
      panes[1].replaceChildren(activityRoot,advanced);
      let loading=null;
      advanced.ontoggle=()=>{if(advanced.open&&!loading)loading=window.mountInspection(run,view,epoch,false,response.data.presentation?.event_labels||{},advancedRoot).catch(error=>{loading=null;failure(error);});};
      await loadOverview();
    }, async () => {
      $("run-provenance").replaceChildren(node("p", "Loading technical evidence…", "muted"));
      const [results, artifacts, lineage] = await Promise.all([readMetrics(), api(`/runs/${run.id}/artifacts?${query({view,limit:Math.min(20,limit())})}`), api(`/runs/${run.id}/lineage?${query({view})}`)]);
      if (!current()) return;
      state.pages = {metrics:results.page.next_cursor, artifacts:artifacts.page.next_cursor};
      state.evidencePaged = {};
      state.pageLimits = {metrics: Math.min(50,limit()), artifacts: Math.min(20,limit())};
      $("run-provenance").replaceChildren(window.quorum.evidenceDetails("Run ID, configuration and provenance", run));
      $("metrics").replaceChildren(); $("artifacts").replaceChildren(); $("lineage").replaceChildren();
      await renderMetrics(results.data, epoch); if (!current()) return;
      renderArtifacts(artifacts.data); renderLineage(lineage); updateMore();
    }, async()=>{chartPane.replaceChildren(node("p","Charts follow the shared time window and each series retains its declared scope. Event filters do not recompute these measurements; choose a pack-provided participant series for participant-level analysis.","muted"),chartRoot);await loadCharts();if(selection)chartRoot.dispatchEvent(new CustomEvent("quorum:range",{detail:selection}));}, async()=>{await loadOverview();decisions=await window.mountActivity(decisionPane,run,view,epoch,selection,true);if(current())await decisions.filter(selection);}];
    function loadCharts(){return chartsLoading ||= window.mountRunCharts(chartRoot,run,view,epoch,async time=>{if(overview)await overview.jump(time);else {await loadActivity();await activity.jump(time);}}).catch(error=>{chartsLoading=null;throw error;});}
    async function show(index) {
      if (!current()) return;
      window.quorum.savePage({tab:index});
      panes.forEach((p,i) => p.hidden = i !== index);
      [...$("run-tabs").children].forEach((b,i) => {b.classList.toggle("active", i === index); b.setAttribute("aria-pressed", String(i === index));});
      if (!pending.has(index)) pending.set(index, loaders[index]().catch(error => {
        pending.delete(index);
        if (current()) {
          const message = node("p", `Could not load this view: ${error.message}. Select its tab to retry.`, "missing");
          panes[index].prepend(message); failure(error);
        }
      }));
      await pending.get(index);

    }
    for (const [i,title] of ["Overview", "Timeline & decisions", "Technical evidence", "Charts", "Outcomes"].entries()) {
      const b = node("button", title); b.type="button";b.onclick=()=>show(i);$("run-tabs").append(b);
    }
    const initialTab=selectedEvent?1:[0,1,2,3,4].includes(state.page?.tab)?state.page.tab:0;
    if(!selectedEvent&&state.page?.event&&initialTab!==2){
      const saved=state.page.event;
      try{selectedEvent=(await api(`/runs/${encodeURIComponent(saved.run)}/events/${encodeURIComponent(saved.id)}?${query({view})}`)).data;}
      catch(error){window.quorum.savePage({event:null});failure(error);}
    }
    const initial=show(initialTab);
    await loadOverview();
    await initial;
    if (selectedEvent && current() && activity) await (initialTab===4&&decisions?decisions:activity).choose(selectedEvent);
  };
})();
