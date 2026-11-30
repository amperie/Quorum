export default function register(q) {
const {state,$,node,api,query,formatTimeNumber,failure}=q;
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
    else if (typeof metric.value_json === "object") row.append(q.evidenceDetails("View result", metric.value_json));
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
  for (const edge of result.data) { const row = node("div", undefined, "lineage-row"), parent = node("button", "Parent " + edge.parent_run_id.slice(0, 8)); parent.onclick = () => q.openRun(edge.parent_run_id).catch(failure); row.append(parent, node("p", "Inherited through commit " + edge.inherited_through_seq)); $("lineage").append(row); }
  if (result.page.has_more || result.meta.unexpanded_edges) $("lineage").append(node("p", "Additional ancestors are available by opening the last parent.", "muted"));
}
function updateMore() { for (const kind of ["metrics", "artifacts"]) {$("more-" + kind).hidden = !state.pages[kind]; $("first-" + kind).disabled = !state.evidencePaged?.[kind];} }
async function moreEvidence(kind, first = false) { const epoch = state.detailEpoch, button = $("more-" + kind); button.disabled = true; try { const result = await api(`/runs/${state.active}/${kind}?${query({view: state.view, limit: state.pageLimits[kind], cursor: first ? null : state.pages[kind]})}`); if (epoch !== state.detailEpoch) return; state.pages[kind] = result.page.next_cursor; state.evidencePaged[kind] = !first; $(kind).replaceChildren(); if (kind === "metrics") await renderMetrics(result.data, epoch); else renderArtifacts(result.data); updateMore(); } finally { button.disabled = false; } }

Object.assign(q,{renderMetrics,renderArtifacts,renderLineage,updateMore,moreEvidence});
}
