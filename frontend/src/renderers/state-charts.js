// Pack-owned numeric facts, using exactly the history shown in the agent detail.
import { decisionAxis } from "../decision-axis";
export function stateChartChoices(rows, title = "Agent state") {
  const choices = new Map();
  for (const row of rows) for (const fact of row.facts) {
    if (!fact.chart_key || fact.number == null) continue;
    const key = JSON.stringify([row.perspective, fact.chart_key, fact.units]);
    choices.set(key, {key, perspective: row.perspective, chartKey: fact.chart_key, units: fact.units,
      label: `${title} · ${fact.label} · ${row.perspective === "agent" ? "Agent observations" : "Researcher snapshots"}`});
  }
  return choices;
}

export function stateChartLines(rows, choice, start, end) {
  const lines = new Map();
  for (const row of rows) {
    if (row.perspective !== choice.perspective) continue;
    const fact = row.facts.find(f => f.chart_key === choice.chartKey && f.units === choice.units);
    if (!fact) continue;
    if (!lines.has(row.actor_id)) lines.set(row.actor_id, []);
    if (BigInt(row.time_us) >= start && BigInt(row.time_us) <= end)
      lines.get(row.actor_id).push({row, fact});
  }
  return lines;
}

export function drawStateChart(q, root, rows, choice, start, end, run, hidden, redraw, onTime) {
  const axis=decisionAxis(run.decision_axis,run.horizon,run.axis_mode||"steps"),format=value=>axis.label(value,q.seconds);
  const {node} = q, lines = stateChartLines(rows, choice, start, end);
  const colors = new Map([...lines.keys()].sort().map((id, i) => [id, `hsl(${(i * 137.5 + 225) % 360} 65% 38%)`]));
  const names = new Map((run.config_json?.actors || []).map(a => [a.actor_id, a.display_name || a.actor_id]));
  const legend = node("div", undefined, "activity-controls");
  legend.setAttribute("aria-label", "Inventory agent lines");
  for (const [id, color] of colors) {
    const label = node("label", `${names.get(id) || id} (${id})`), toggle = node("input");
    toggle.type = "checkbox"; toggle.checked = !hidden.has(id);
    toggle.onchange = () => {if (toggle.checked) hidden.delete(id); else hidden.add(id); redraw();};
    label.style.color = color; label.append(toggle); legend.append(label);
  }
  root.append(legend);
  const visible = [...lines].filter(([id]) => !hidden.has(id));
  const values = visible.flatMap(([, samples]) => samples.map(s => s.fact.number));
  if (!values.length) {root.append(node("p", "No inventory observations in this time range for the selected agents.")); return;}
  if (!values.every(Number.isSafeInteger)) {root.append(node("p", "Values exceed browser plotting precision; inspect the individual recorded inventory.")); return;}
  const low = values.reduce((a, b) => Math.min(a, b)), high = values.reduce((a, b) => Math.max(a, b)), span = axis.position(end) - axis.position(start) || 1n;
  const make = (tag, attrs) => {const el = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value); return el;};
  const svg = make("svg", {viewBox: "0 0 800 260", role: "group", "aria-label": choice.label});
  const x = sample => 90 + Number((axis.position(sample.row.time_us) - axis.position(start)) * 680000n / span) / 1000;
  const y = sample => 210 - (sample.fact.number - low) / (high - low || 1) * 180;
  const text = (value, x, y, anchor = "start") => {const el = make("text", {x, y, "text-anchor": anchor, "font-size": 13, fill: "#465469"}); el.textContent = value; svg.append(el);};
  for (const value of new Set([low, high])) {
    const height = y({fact: {number: value}});
    svg.append(make("line", {x1: 90, x2: 770, y1: height, y2: height, stroke: "#dce3ec"}));
    text(value.toLocaleString(), 80, height + 4, "end");
  }
  text(choice.units, 90, 16); text(format(start), 90, 244); text(format(end), 770, 244, "end");
  const tooltip = q.chartTooltip(root), detail = node("p", "Select a point to inspect its recorded value.", "metric-explanation");
  let sampled = false;
  for (const [id, all] of visible) {
    const budget = Math.min(500, q.state.context.limits.max_points);
    const samples = all.length > budget ? Array.from({length: budget}, (_, i) => all[Math.floor(i * (all.length - 1) / (budget - 1))]) : all;
    sampled ||= samples.length !== all.length;
    const color = colors.get(id);
    if (samples.length) svg.append(make("polyline", {points: samples.map(s => `${x(s)},${y(s)}`).join(" "), fill: "none", stroke: color, "stroke-width": 2, "data-agent": id}));
    for (const sample of samples) {
      const {row, fact} = sample;
      const label = `${names.get(id) || id} (${id}) · ${format(row.time_us)} · ${q.seconds(row.time_us,run.horizon)} · ${fact.label}: ${fact.value}`;
      const dot = make("circle", {cx: x(sample), cy: y(sample), r: 4, fill: color, tabindex: 0, role: "button", "aria-label": label, "data-agent": id});
      tooltip(dot, [label, fact.observed_at_us == null ? "Observation time not separately recorded" : `Observed at ${q.seconds(fact.observed_at_us, run.horizon)}`, `Source: ${row.perspective} · commit ${row.commit_seq}`]);
      const pick = () => {detail.textContent = label; Promise.resolve(onTime(row.time_us, label)).catch(q.failure);};
      dot.onclick = pick; dot.onkeydown = e => {if (["Enter", " "].includes(e.key)) {e.preventDefault(); pick();}};
      svg.append(dot);
    }
  }
  const plot = node("div", undefined, "chart-plot"); plot.tabIndex = 0; plot.append(svg);
  root.append(plot, detail, node("p", `${choice.perspective === "agent" ? "Recorded agent inputs, which may reflect delayed observations." : "Researcher-only world snapshots."} Same values and timestamps as the individual inventory graphs. Lines connect observations; intermediate values are not inferred.${sampled ? " Uniform sampling with endpoints retained; narrow the time range for more detail." : " All recorded points shown."}`, "muted"));
}
