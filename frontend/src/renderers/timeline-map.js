// Generic recorded-event map; the pack chooses the progress series and its meaning.
import "../timeline-map.css";

export function timelineGroups(events, start, end, bins = 20) {
  const span = BigInt(end) - BigInt(start) || 1n, groups = [];
  const rows = events.filter(e => BigInt(e.sim_time_us) >= BigInt(start) && BigInt(e.sim_time_us) <= BigInt(end))
    .sort((a,b) => Number(BigInt(a.sim_time_us)-BigInt(b.sim_time_us)) || a.seq-b.seq);
  for (const event of rows) {
    const last = groups.at(-1);
    if (last && (BigInt(event.sim_time_us)-BigInt(last[0].sim_time_us))*BigInt(bins-1) < span) last.push(event);
    else groups.push([event]);
  }
  return groups;
}

export function drawTimelineMap(root, events, range, series, q, choose) {
  root.replaceChildren();
  const heading = q.node("h4", "Progress and event map");
  const note = q.node("p", "Time runs downward. Hover or focus a marker or event card to connect it to its explanation; click to inspect. Nearby events share a marker. Event markers cover this page; the progress line covers the selected time window.", "muted");
  const scroll = q.node("div", undefined, "timeline-map-scroll"), canvas = q.node("div", undefined, "timeline-map-canvas");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 650 480"); svg.setAttribute("aria-label", "Recorded progress and event markers");
  const box = q.node("div", undefined, "timeline-callout");box.hidden=true;box.setAttribute("aria-live","polite");
  canvas.append(svg,box);scroll.append(canvas);root.append(heading,note,scroll);
  const make=(tag,attrs,text)=>{const el=document.createElementNS(svg.namespaceURI,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));if(text!==undefined)el.textContent=text;svg.append(el);return el;};
  const [start,end]=range, span=BigInt(end)-BigInt(start)||1n;
  const y=time=>32+Number((BigInt(time)-BigInt(start))*42000n/span)/100;
  const text=(label,x,at)=>make("text",{x,y:at,"font-size":12,fill:"#465469"},label);
  text("Events",15,16);text(q.seconds(start,end),55,36);text(q.seconds(end,end),55,452);
  make("line",{x1:40,x2:40,y1:32,y2:452,stroke:"#8193ad","stroke-width":3});
  const points=(series?.points||[]).filter(p=>BigInt(p.time_us)>=BigInt(start)&&BigInt(p.time_us)<=BigInt(end));
  const values=points.filter(p=>p.value!=null).map(p=>Number(p.value));
  if(values.length){
    const low=Math.min(...values),high=Math.max(...values),x=value=>145+155*(value-low)/(high-low||1);
    text(`${series.definition.label} (${series.definition.units})`,125,16);
    let path="",previous=null;
    for(const p of points){if(p.value==null){previous=null;continue;}const px=x(p.value),py=y(p.time_us);
      path+=previous?` V${py} H${px}`:` M${px},${py}`;previous=p;}
    make("path",{d:path,fill:"none",stroke:"#087f8c","stroke-width":3});
    for(const p of points)if(p.value!=null)make("circle",{cx:x(p.value),cy:y(p.time_us),r:3,fill:"#087f8c"});
    text(String(low),140,474);if(high!==low)text(String(high),285,474);
    root.append(q.node("p",`${series.definition.description} Steps use recorded samples; missing values are not zero.`,"muted"));
  }else text(series?.definition?.label?"No measured progress in this window":"No recorded progress series",125,16);
  const connector=make("path",{fill:"none",stroke:"#245ca6","stroke-width":2});
  const markers=new Map();let active=null;
  const dismiss=()=>{box.hidden=true;connector.setAttribute("d","");active?.classList.remove("active");};
  box.onkeydown=e=>{if(e.key==="Escape"){e.preventDefault();active?.focus();dismiss();}};
  const reveal=(group,point,event=group[0])=>{
    active?.classList.remove("active");active=point;point.classList.add("active");
    const at=y(group[0].sim_time_us);connector.setAttribute("d",`M40,${at} H310 L332,${Math.min(at,300)+16}`);
    box.hidden=false;box.style.top=`${Math.min(at,300)/480*100}%`;
    box.replaceChildren(q.node("strong",`${q.seconds(event.sim_time_us,end)} · ${event.presentation?.title||event.type}`));
    const facts=Object.entries(event.presentation?.fields||{}).slice(0,4).map(([k,v])=>`${k}: ${v}`).join(" · ");
    if(facts)box.append(q.node("p",facts));
    const open=q.node("button","Inspect recorded evidence");open.onclick=()=>choose(event);box.append(open);
    if(group.length>1){const select=q.node("select");select.setAttribute("aria-label","Events at this marker");
      group.forEach((e,i)=>select.append(new Option(`${q.seconds(e.sim_time_us,end)} · ${e.presentation?.title||e.type}`,String(i))));
      select.value=String(group.indexOf(event));select.onchange=()=>{reveal(group,point,group[Number(select.value)]);box.querySelector("select").focus();};box.append(select);}
  };
  for(const group of timelineGroups(events,start,end)){
    const point=make("circle",{cx:40,cy:y(group[0].sim_time_us),r:6,tabindex:0,role:"button",class:"timeline-marker",
      "aria-label":`${group.length} event${group.length===1?"":"s"} near ${q.seconds(group[0].sim_time_us,end)}: ${group[0].presentation?.title||group[0].type}`});
    point.onmouseenter=point.onfocus=()=>reveal(group,point);
    point.onclick=()=>{reveal(group,point);if(group.length===1)choose(group[0]);else box.querySelector("select").focus();};
    point.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();point.onclick();}if(e.key==="Escape")dismiss();};
    if(group.length>1)text(String(group.length),16,y(group[0].sim_time_us)+4);
    for(const e of group)markers.set(e.id,()=>reveal(group,point,e));
  }
  return event=>markers.get(event.id)?.();
}
