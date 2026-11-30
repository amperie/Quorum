"use strict";
import { formatNumber } from "./format";
const $ = id => document.getElementById(id);
const state = {token: "", context: null, experiment: "", arm: "", cursor: null, runs: [], selected: new Set(), active: null, view: null, listEpoch: 0, detailEpoch: 0, pages: {}};
function savePage(update){state.page={...state.page,...update};history.replaceState(null,"",location.pathname+location.search+"#"+encodeURIComponent(JSON.stringify(state.page)));}
const formatTimeNumber = value => {
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  if (Math.abs(number) < 0.05) return "0";
  return number.toLocaleString("en-US", {useGrouping:false, minimumFractionDigits:1, maximumFractionDigits:1});
};
const timeText = value => String(value).replace(/(?<![\w.])(-?\d+(?:\.\d+)?(?:e[+-]?\d+)?)(?:–(-?\d+(?:\.\d+)?(?:e[+-]?\d+)?))? (seconds?|s|min|h)\b/gi,
  (_, first, last, unit) => `${formatTimeNumber(first)}${last === undefined ? "" : "–" + formatTimeNumber(last)} ${unit}`);
const node = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = ["pre", "code"].includes(tag) ? String(text) : timeText(typeof text === "number" ? formatNumber(text) : text); if (cls) n.className = cls; return n; };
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
function query(values) { const params = new URLSearchParams(); for (const [key, value] of Object.entries(values)) { if (value === null || value === undefined || value === "") continue; if (Array.isArray(value)) value.forEach(v => params.append(key, v)); else params.set(key, typeof value === "object" ? JSON.stringify(value) : String(value)); } return params.toString(); }
const inFlight = new Map();
function api(path, options = {}) {
  const detailEpoch=state.detailEpoch,listEpoch=state.listEpoch;
  const headers = {"X-Quorum-Client":"browser", ...(state.token?{Authorization: "Bearer " + state.token}:{}), ...(options.body ? {"Content-Type": "application/json"} : {}), ...options.headers};
  const shared = !options.signal && (!options.method || options.method === "GET" || ["/read-views", "/experiment-summary", "/inspection", "/comparisons/diff"].includes(path));
  const key = JSON.stringify([path, options.method || "GET", options.body, headers, Boolean(options.binary),detailEpoch,listEpoch]);
  if (shared && inFlight.has(key)) return inFlight.get(key).then(value=>structuredClone(value));
  const pending = request().catch(error=>{error.stale ||= detailEpoch!==state.detailEpoch || listEpoch!==state.listEpoch;throw error;}).finally(() => {if (shared && inFlight.get(key) === pending) inFlight.delete(key);});
  if (shared) inFlight.set(key, pending);
  return pending.then(value=>structuredClone(value));
  async function request() {
  const response = await fetch("/api/v1" + path, {...options, headers});
  if (!response.ok) { const body = await response.json().catch(() => ({}));
    const endpoint=path.split("?")[0].replace(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi,":id");
    const error = new Error((body.error?.message || `Request failed (${response.status})`)+(response.status===413?` (${options.method||"GET"} ${endpoint})`:"")); error.status = response.status;
    error.stale=detailEpoch!==state.detailEpoch || listEpoch!==state.listEpoch;
    if(response.status===401&&!error.stale){++state.detailEpoch;state.token="";window.dispatchEvent(new Event("quorum:unauthorized"));}
    throw error; }
  return options.binary ? response.blob() : response.json();
  }
}
const limit = () => Math.min(100, state.context.limits.max_page_size);
const post = (path, body) => api(path, {method: "POST", body: JSON.stringify(body)});

export const panels = {};
export const runtime = {state, $ , node, api, post, query, limit, seconds, timeValue, timeMicros, savePage, formatTimeNumber, timeText, chartTooltip, runEfficiency};
