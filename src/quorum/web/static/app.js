"use strict";
const $ = id => document.getElementById(id);
const state = {token: "", context: null, experiment: "", arm: "", cursor: null, runs: [], selected: new Set(), active: null, view: null, listEpoch: 0, detailEpoch: 0, pages: {}};
function savedPage(){try{return JSON.parse(decodeURIComponent(location.hash.slice(1))) || {};}catch{return {};}}
function savePage(update){state.page={...state.page,...update};history.replaceState(null,"",location.pathname+location.search+"#"+encodeURIComponent(JSON.stringify(state.page)));}
const formatTimeNumber = value => {
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  if (Math.abs(number) < 0.05) return "0";
  return number.toLocaleString("en-US", {useGrouping:false, minimumFractionDigits:1, maximumFractionDigits:1});
};
const timeText = value => String(value).replace(/(?<![\w.])(-?\d+(?:\.\d+)?(?:e[+-]?\d+)?)(?:–(-?\d+(?:\.\d+)?(?:e[+-]?\d+)?))? (seconds?|s|min|h)\b/gi,
  (_, first, last, unit) => `${formatTimeNumber(first)}${last === undefined ? "" : "–" + formatTimeNumber(last)} ${unit}`);
const node = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = ["pre", "code"].includes(tag) ? String(text) : timeText(text); if (cls) n.className = cls; return n; };
let tooltipId=0,activeTooltip=null;
const tooltipRoots=new WeakSet();
document.addEventListener("keydown",event=>{if(event.key==="Escape"&&activeTooltip)activeTooltip.hidden=true;});
function chartTooltip(root) {
  const tip=node("div",undefined,"chart-tooltip");tip.id=`chart-tooltip-${++tooltipId}`;tip.role="tooltip";tip.hidden=true;root.append(tip);
  if(!tooltipRoots.has(root)){tooltipRoots.add(root);root.addEventListener("scroll",()=>{const current=root.querySelector(".chart-tooltip");if(current)current.hidden=true;},true);}
  return (target,content)=>{
    target.setAttribute("aria-describedby",tip.id);
    const show=event=>{
      if(activeTooltip&&activeTooltip!==tip)activeTooltip.hidden=true;activeTooltip=tip;
      tip.textContent=timeText((typeof content==="function"?content(event):content).filter(Boolean).join("\n"));tip.hidden=false;
      const rect=target.getBoundingClientRect(),x=event.clientX??rect.right,y=event.clientY??rect.top;
      tip.style.left=`${Math.max(8,Math.min(x+12,innerWidth-tip.offsetWidth-8))}px`;
      tip.style.top=`${Math.max(8,Math.min(y+12,innerHeight-tip.offsetHeight-8))}px`;
    };
    for(const name of ["mouseenter","mousemove","focus"])target.addEventListener(name,show);
    for(const name of ["mouseleave","blur"])target.addEventListener(name,()=>{tip.hidden=true;});
    target.addEventListener("keydown",event=>{if(event.key==="Escape")tip.hidden=true;});
  };
}
function runEfficiency(run) {
  if(run.scenario!=="market")return null;
  const metrics=(run.summary_metrics||[]).filter(m=>m.metric_key==="allocative_efficiency_percent" &&
    String(m.source_commit_seq)===String(run.last_commit_seq) &&
    [m.scope_json,m.horizon_json,m.parameters_json].every(v=>!Object.keys(v||{}).length));
  const metric=metrics.length===1?metrics[0]:null,value=metric?.value_json;
  const valid=run.status==="completed" && !metric?.missing_reason && typeof value==="number" && Number.isFinite(value);
  const unavailable=run.metric_unavailability?.allocative_efficiency_percent;
  const badge=node("span",`Allocative efficiency: ${valid?value.toLocaleString("en-US",{maximumFractionDigits:2})+"%":unavailable?"Not configured":run.status==="running"||run.status==="queued"?"Pending":"Unavailable"}`,"run-efficiency");
  badge.title=valid?"Whole-run realized gains divided by maximum potential gains, times 100. Recorded final metric.":
    unavailable||(run.status!=="completed"?"Whole-run efficiency requires a completed run.":metric?.missing_reason||"A unique final whole-run efficiency metric is not recorded; the private-value benchmark may be disabled or undefined.");
  return badge;
}
const timeValue = value => {const n = BigInt(value), fraction = String(n % 1000000n).padStart(6,"0").replace(/0+$/,""); return `${n / 1000000n}${fraction ? "." + fraction : ""}`;};
const seconds = (value, horizon = value) => {
  const span = BigInt(horizon), scale = span >= 3600000000n ? 3600000000n : span >= 60000000n ? 60000000n : 1000000n;
  const tenths = (BigInt(value)*10n + scale/2n)/scale;
  return `${tenths === 0n ? "0" : `${tenths/10n}.${tenths%10n}`} ${scale === 3600000000n ? "h" : scale === 60000000n ? "min" : "seconds"}`;
};
const timeMicros = value => {if (!/^\d+(\.\d{1,6})?$/.test(value)) throw new Error("Enter nonnegative seconds with at most six decimal places."); const [whole, fraction=""] = value.split("."); return BigInt(whole)*1000000n + BigInt(fraction.padEnd(6,"0"));};
function notice(message = "") { $("notice").textContent = message; $("notice").hidden = !message; }
function failure(error) { notice(error.message); if (error.status === 409) { state.view = null; $("detail").hidden = true; $("comparison").hidden = true; $("story").hidden = true; } }
function query(values) { const params = new URLSearchParams(); for (const [key, value] of Object.entries(values)) { if (value === null || value === undefined || value === "") continue; if (Array.isArray(value)) value.forEach(v => params.append(key, v)); else params.set(key, typeof value === "object" ? JSON.stringify(value) : String(value)); } return params.toString(); }
const inFlight = new Map();
function api(path, options = {}) {
  const headers = {"X-Quorum-Client":"browser", ...(state.token?{Authorization: "Bearer " + state.token}:{}), ...(options.body ? {"Content-Type": "application/json"} : {}), ...options.headers};
  const shared = !options.signal && (!options.method || options.method === "GET" || ["/read-views", "/experiment-summary", "/inspection", "/comparisons/diff"].includes(path));
  const key = JSON.stringify([path, options.method || "GET", options.body, headers, Boolean(options.binary)]);
  if (shared && inFlight.has(key)) return inFlight.get(key);
  const pending = request().finally(() => {if (shared && inFlight.get(key) === pending) inFlight.delete(key);});
  if (shared) inFlight.set(key, pending);
  return pending;
  async function request() {
  const response = await fetch("/api/v1" + path, {...options, headers});
  if (!response.ok) { const body = await response.json().catch(() => ({})); const error = new Error(body.error?.message || `Request failed (${response.status})`); error.status = response.status;
    if(response.status===401){++state.detailEpoch;state.token="";$("workspace").hidden=true;$("login").hidden=false;}
    throw error; }
  return options.binary ? response.blob() : response.json();
  }
}
const limit = () => Math.min(100, state.context.limits.max_page_size);
const post = (path, body) => api(path, {method: "POST", body: JSON.stringify(body)});
function selection() { $("delete-selected").disabled = !state.selected.size; const all = $("select-all-runs"); all.checked = state.runs.length > 0 && state.selected.size === state.runs.length; all.indeterminate = state.selected.size > 0 && !all.checked; $("selection-count").textContent = state.selected.size; $("compare").disabled = (state.selected.size < 2 || state.selected.size > 20) || !window.compareRuns; }
async function loadRuns(append = false) {
  const epoch = ++state.listEpoch;
  if (!append) {
    savePage({experiment:state.experiment,run:null,tab:0,event:null,comparison:null,filters:Object.fromEntries([...$("filters").querySelectorAll("input,select")].map(el=>[el.id,el.value]))});
    ++state.detailEpoch; state.active = null; state.view = null; $("detail").hidden = true; $("comparison").hidden = true;
    state.runs = []; state.selected.clear(); $("runs").replaceChildren(); selection();
    window.dispatchEvent(new Event("quorum:runs-loading"));
  }
  notice(); $("run-count").textContent = "Loading runs…";
  const filters = {}; if (state.arm) filters.arm = state.arm; if (state.experiment) filters.experiment_id = state.experiment; if ($("status").value) filters.status = $("status").value; if ($("scenario").value.trim()) filters.scenario = $("scenario").value.trim();
  for (const key of ["arm", "split", "campaign_kind", "template_id", "config_hash"]) {const value = $("filter-" + key)?.value.trim(); if (value) filters[key] = value;}
  const result = await api("/runs?" + query({filters, metric_keys:["allocative_efficiency_percent"], search: $("search").value, sort: $("sort").value, descending: $("sort").value === "created_at", limit: limit(), cursor: append ? state.cursor : null}), {cache:"no-store"});
  if (epoch !== state.listEpoch) return;
  if (!append) { state.runs = []; state.selected.clear(); $("runs").replaceChildren(); selection(); }
  state.runs.push(...result.data); state.cursor = result.page.next_cursor;
  for (const run of result.data) {
    const tr = node("tr"), checkCell = node("td"), check = node("input"); check.type = "checkbox"; check.dataset.runId = run.id; check.setAttribute("aria-label", "Select " + run.name); check.onchange = () => {if (check.checked) state.selected.add(run.id); else state.selected.delete(run.id); selection();}; checkCell.append(check); tr.append(checkCell);
    const title = node("td"), open = node("button", run.name || "Recorded run"); open.dataset.runName = run.name; open.title = run.condition_description || run.name; open.onclick = () => openRun(run.id).catch(failure); title.append(open); const efficiency=runEfficiency(run); if(efficiency)title.append(efficiency); title.append(node("small", run.description)); const study = node("td"), studyButton = node("button", run.experiment_name || "Recorded study");
    studyButton.dataset.experimentId = run.experiment_id;
    studyButton.onclick = () => window.openExperiment(run.experiment_id).catch(failure);
    study.append(studyButton); const arm = node("td", run.arm_label || run.arm); arm.title = run.arm_description || ""; tr.append(title, arm, study, node("td", run.continuation_seed));
    const status = node("td"); status.append(node("span", run.status, "badge " + run.status)); tr.append(status, node("td", seconds(run.horizon))); const actions = node("td"), remove = node("button", "Delete"); remove.setAttribute("aria-label", "Delete " + run.name); remove.onclick = () => confirmDeletion([run.id]); actions.append(remove); tr.append(actions); $("runs").append(tr);
  }
  $("empty").hidden = state.runs.length !== 0; $("run-count").textContent = `${state.runs.length} runs loaded${state.cursor ? " · more available" : ""}`; $("more-runs").hidden = !state.cursor;
  selection(); state.listRevision = result.meta.revision;
  if (!append) window.dispatchEvent(new Event("quorum:runs-loaded"));
}
function fact(label, value) { const n = node("div", undefined, "fact"); n.append(node("small", label), node("span", value ?? "Unavailable")); return n; }
async function openRun(id, pinnedView = null, selectedEvent = null) {
  savePage({run:id,comparison:null,...(state.page?.run===id?{}:{tab:0,event:null})});
  const epoch = ++state.detailEpoch; state.active = id; state.view = null; $("detail").hidden = true; $("comparison").hidden = true; notice("Loading recorded evidence…");
  const captured = pinnedView ? {data: pinnedView} : await post("/read-views", {run_ids: [id]}); if (epoch !== state.detailEpoch) return;
  const view = captured.data;
  const explanation = await post("/experiment-summary", {run_ids:[id], view});
  const run = {data: explanation.data.runs.find(r => r.id === id)};
  if (epoch !== state.detailEpoch) return;
  state.view = view; state.pages = {}; state.metricDefinitions = new Map();
  $("run-title").textContent = run.data.name || "Run details"; $("run-identity").textContent = id;
  $("run-facts").replaceChildren(fact("Status", run.data.status), fact("Seed", run.data.continuation_seed), fact("Planned end time", seconds(run.data.horizon)));
  const elapsed=run.data.elapsed_seconds;
  const duration=elapsed==null?"Not recorded":elapsed<60?`${elapsed.toFixed(2)} s`:`${Math.floor(elapsed/3600)?Math.floor(elapsed/3600)+" h ":""}${Math.floor(elapsed/60)%60} min ${(elapsed%60).toFixed(1)} s`;
  const timingFact=fact("Elapsed run time",duration);timingFact.title="Recorded wall-clock execution time, including model calls and storage. Separate from simulated time.";$("run-facts").append(timingFact);
  $("metrics").replaceChildren(); $("artifacts").replaceChildren(); $("lineage").replaceChildren(); $("inspection-mount").replaceChildren();
  updateMore(); $("detail").hidden = false; notice();
  await Promise.all([window.mountRunDetail(run.data, view, epoch, selectedEvent, explanation), window.mountRunNavigation?.(run.data, epoch)]);
  if (epoch === state.detailEpoch) {$("detail").tabIndex = -1; $("detail").focus({preventScroll:true}); $("detail").scrollIntoView({block:"start"});}
}
async function renderMetrics(rows, epoch) {
  const lookup = state.metricDefinitions;
  const ids = [...new Set(rows.map(m => m.definition_id))].filter(id => !lookup.has(id));
  const definitions = ids.length ? (await api("/metric-definitions?" + query({ids}))).data : [];
  if (epoch !== state.detailEpoch) return;
  definitions.forEach(d => lookup.set(d.id, d));
  if (!rows.length && !$("metrics").children.length) $("metrics").append(node("p", "No recorded metrics at this boundary.", "muted"));
  for (const metric of rows) {
    const row = node("div", undefined, "metric-row"), label = node("span", metric.metric_key), definition = lookup.get(metric.definition_id);
    label.append(node("small", `${definition?.units || "Units unavailable"} · ${definition?.direction || "neutral"} · commit ${metric.source_commit_seq}`)); row.append(label);
    if (metric.missing_reason) { const value = node("span", "Unavailable"); value.title = metric.missing_reason; row.append(value); }
    else if (typeof metric.value_json === "object") row.append(window.quorum.evidenceDetails("View result", metric.value_json));
    else row.append(node("strong", definition?.units === "seconds" ? formatTimeNumber(metric.value_json) : metric.value_json));
    $("metrics").append(row);
  }
}
function renderArtifacts(rows) {
  if (!rows.length && !$("artifacts").children.length) $("artifacts").append(node("p", "No available artifacts.", "muted"));
  for (const artifact of rows) { const row = node("div", undefined, "artifact-row"), label = node("span", artifact.logical_name); label.append(node("small", `${artifact.media_type} · ${artifact.size_bytes} bytes`)); const button = node("button", "Download"); button.onclick = async () => { try {const blob = await api(`/artifacts/${artifact.id}/content?${query({view: state.view})}`, {binary: true}); const url = URL.createObjectURL(blob), link = node("a"); link.href = url; link.download = artifact.logical_name.replace(/[^a-zA-Z0-9_.-]/g, "_"); link.click(); setTimeout(() => URL.revokeObjectURL(url), 10000);} catch(error) {failure(error);} }; row.append(label, button); $("artifacts").append(row); }
}
function renderLineage(result) {
  if (!result.data.length) $("lineage").append(node("p", "Root run · no inherited prefix.", "muted"));
  for (const edge of result.data) { const row = node("div", undefined, "lineage-row"), parent = node("button", "Parent " + edge.parent_run_id.slice(0, 8)); parent.onclick = () => openRun(edge.parent_run_id).catch(failure); row.append(parent, node("p", "Inherited through commit " + edge.inherited_through_seq)); $("lineage").append(row); }
  if (result.page.has_more || result.meta.unexpanded_edges) $("lineage").append(node("p", "Additional ancestors are available by opening the last parent.", "muted"));
}
function updateMore() { for (const kind of ["metrics", "artifacts"]) {$("more-" + kind).hidden = !state.pages[kind]; $("first-" + kind).disabled = !state.evidencePaged?.[kind];} }
async function moreEvidence(kind, first = false) { const epoch = state.detailEpoch, button = $("more-" + kind); button.disabled = true; try { const result = await api(`/runs/${state.active}/${kind}?${query({view: state.view, limit: state.pageLimits[kind], cursor: first ? null : state.pages[kind]})}`); if (epoch !== state.detailEpoch) return; state.pages[kind] = result.page.next_cursor; state.evidencePaged[kind] = !first; $(kind).replaceChildren(); if (kind === "metrics") await renderMetrics(result.data, epoch); else renderArtifacts(result.data); updateMore(); } finally { button.disabled = false; } }
async function connect(signIn=false){
  const page=savedPage();
  if(signIn){await post("/session",{});state.token="";$("token").value="";}
  state.context=(await api("/context",{signal:AbortSignal.timeout(30000)})).data;
  $("startup").hidden=true;$("store-id").textContent=state.context.store_id;$("login").hidden=true;$("workspace").hidden=false;
  watchDeletions();
  state.experiment=typeof page.experiment==="string"?page.experiment:"";
  for(const el of $("filters").querySelectorAll("input,select"))if(typeof page.filters?.[el.id]==="string")el.value=page.filters[el.id];
  state.arm=typeof page.arm==="string"?page.arm:"";
  if(window.restoreNavigation) await window.restoreNavigation(page);
  else await loadRuns();
  savePage(page);
  if(typeof page.run==="string")await openRun(page.run);
  else if(Array.isArray(page.comparison)&&page.comparison.length>=2&&page.comparison.length<=20)await window.compareRuns(page.comparison);
}
$("login-form").onsubmit = async event => {event.preventDefault(); $("login-error").textContent = ""; state.token = $("token").value; try {await connect(true);} catch(error) {state.token="";if ($("workspace").hidden) $("login-error").textContent = error.message; else failure(error);} };
$("filters").onsubmit = event => {event.preventDefault(); if (state.experiment && $("filter-arm")) state.arm = $("filter-arm").value.trim(); savePage({arm:state.arm}); loadRuns().catch(failure);};
$("more-runs").onclick = () => loadRuns(true).catch(failure);
$("more-metrics").onclick = () => moreEvidence("metrics").catch(failure);
$("more-artifacts").onclick = () => moreEvidence("artifacts").catch(failure);
$("first-metrics").onclick = () => moreEvidence("metrics", true).catch(failure);
$("first-artifacts").onclick = () => moreEvidence("artifacts", true).catch(failure);
$("all-runs").onclick = async () => {
  state.experiment = ""; state.arm = ""; $("filters").reset(); inFlight.clear();
  window.showRunList?.(); savePage({screen:"runs",arm:""});
  $("scope-label").textContent = "Browse recorded runs across your experiments. Select a study to explore its results.";
  try {await loadRuns(); $("filters").scrollIntoView({block:"start"});} catch(error) {failure(error);}
};
$("refresh").onclick = async () => {
  $("refresh").disabled = true; inFlight.clear();
  try {await connect();} catch(error) {failure(error);} finally {$("refresh").disabled = false;}
};
$("logout").onclick = async () => {try{await api("/session",{method:"DELETE"});state.token="";location.reload();}catch(error){failure(error);}};
$("close-detail").onclick = () => {++state.detailEpoch; state.view = null; $("detail").hidden = true;savePage({run:null,event:null});window.dispatchEvent(new Event("quorum:run-closed"));};
$("compare").onclick = () => window.compareRuns?.([...state.selected]).catch(failure);
window.quorum = {state, $, node, api, post, query, notice, failure, limit, openRun, selection, renderMetrics, renderArtifacts, renderLineage, updateMore, seconds, timeValue, timeMicros,savePage,formatTimeNumber,timeText,loadRuns,chartTooltip,runEfficiency,watchDeletions,invalidateReads:()=>inFlight.clear()};
window.addEventListener("DOMContentLoaded",()=>{$("login").hidden=true;$("startup").hidden=false;connect().catch(error=>{if($("workspace").hidden){$("login").hidden=false;if(error.status!==401)$("login-error").textContent=error.message;}else failure(error);}).finally(()=>{$("startup").hidden=true;});});

let deletion = null, deleting = false;
$("select-all-runs").onchange = event => {
  state.selected = new Set(event.target.checked ? state.runs.map(run => run.id) : []);
  document.querySelectorAll("#runs input[type=checkbox]").forEach(check => {check.checked = state.selected.has(check.dataset.runId);});
  selection();
};
$("delete-selected").onclick = () => confirmDeletion([...state.selected]);
$("delete-cancel").onclick = () => {deletion = null; $("delete-dialog").close();};
$("delete-dialog").addEventListener("cancel", event => {if (deleting) event.preventDefault(); else deletion = null;});
async function confirmDeletion(ids) {
  if (ids.length > 100) {notice("Select at most 100 runs per deletion."); return;}
  const current = {run_ids: ids}; deletion = current;
  $("delete-run-list").replaceChildren(...ids.map(id => node("li", `${state.runs.find(run => run.id === id)?.name || "Run"} (${id})`)));
  $("delete-summary").textContent = "Checking dependencies…"; $("delete-confirm").disabled = true;
  $("delete-dialog").showModal();
  try {
    const result = (await post("/runs/delete", current)).data;
    if (deletion !== current) return;
    current.fingerprint = result.fingerprint;
    $("delete-summary").textContent = result.blockers.length ? "Deletion blocked. Stop active runs or resolve surviving child runs, saved analyses, and artifact dependencies first: " + result.blockers.join(", ") : `${ids.length} run(s) and ${result.artifact_count} owned artifact(s) will be deleted.`;
    $("delete-confirm").disabled = result.blockers.length > 0;
  } catch(error) {if (deletion === current) $("delete-summary").textContent = error.message;}
}
$("delete-confirm").onclick = async () => {
  if (!deletion?.fingerprint || deleting) return;
  deleting = true; $("delete-confirm").disabled = true; $("delete-cancel").disabled = true;
  $("delete-summary").textContent = "Deleting selected runs…";
  try {
    const result = (await post("/runs/delete", deletion)).data;
    deletion = null; $("delete-dialog").close(); inFlight.clear();
    ++state.detailEpoch; state.active = null; state.view = null;
    $("detail").hidden = true; $("comparison").hidden = true; $("story").hidden = true;
    window.dispatchEvent(new Event("quorum:refresh"));
    await loadRuns();
    watchDeletions(result);
  } catch(error) {if (!deletion) failure(error); else {$("delete-summary").textContent = error.status === 409 ? "The data changed or deletion is blocked. Cancel and review a fresh preview." : error.message; $("delete-confirm").disabled = error.status === 409;}}
  finally {deleting = false; $("delete-cancel").disabled = false;}
};
const cleanupOperations = new Map();
let cleanupTimer = null, cleanupReading = false;
function renderCleanup() {
  let root = $("deletion-progress");
  if (!root) {root=node("section",undefined,"notice");root.id="deletion-progress";root.setAttribute("aria-label","Deletion progress");$("notice").after(root);}
  root.hidden = !cleanupOperations.size;root.replaceChildren();
  for(const item of cleanupOperations.values()){
    const row=node("div"),done=item.state==="succeeded",total=item.total_objects??0,count=item.completed_objects??0;
    row.dataset.operation=item.operation_id;
    const status=node("p",done?"Deletion complete.":`Removed from the workspace. Cleaning stored objects: ${count} of ${total}.`);status.role="status";
    const bar=node("progress");bar.max=Math.max(1,total);bar.value=done?bar.max:count;bar.setAttribute("aria-label","Stored objects removed");
    row.append(status,bar);
    if(item.retrying_objects)row.append(node("p",`${item.retrying_objects} object(s) waiting for automatic retry. Cleanup resumes after a server restart.`));
    if(!done&&count===total)status.textContent="Removed from the workspace. Finalizing deletion…";
    if(done){const dismiss=node("button","Dismiss");dismiss.onclick=()=>{cleanupOperations.delete(item.operation_id);renderCleanup();};row.append(dismiss);}
    root.append(row);
  }
}
function watchDeletions(receipt=null){
  if(receipt){cleanupOperations.set(receipt.operation_id,receipt);renderCleanup();}
  if(cleanupReading||cleanupTimer)return;
  void pollCleanup();
}
async function pollCleanup(){
  cleanupTimer=null;if($("workspace").hidden)return;cleanupReading=true;let retryRead=false;
  try{
    const pending=(await api("/deletions",{cache:"no-store"})).data;
    const ids=new Set(pending.map(item=>item.operation_id));
    for(const item of pending)cleanupOperations.set(item.operation_id,item);
    for(const [id,item] of cleanupOperations){
      if(!ids.has(id)&&item.state!=="succeeded"){
        const completed=(await api(`/deletions/${id}`,{cache:"no-store"})).data[0];cleanupOperations.set(id,completed);
      }
    }
    renderCleanup();
  }catch(error){if(error.status!==401){retryRead=true;renderCleanup();$("deletion-progress").hidden=false;$("deletion-progress").append(node("p","Cleanup status unavailable; checking again shortly."));}}
  finally{cleanupReading=false;if(!$("workspace").hidden&&(retryRead||[...cleanupOperations.values()].some(item=>item.state!=="succeeded")))cleanupTimer=setTimeout(pollCleanup,2000);}
}
