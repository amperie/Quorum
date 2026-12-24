"use strict";
import { formatOutcome, formatSimTime } from "../format";
import { decisionAxis } from "../decision-axis";
export default function register(q, panels) {
  const {node, post, query, api, state, failure, seconds} = q;
  const button=(text,fn)=>{const b=node("button",text);b.type="button";b.onclick=()=>Promise.resolve().then(fn).catch(failure);return b;};
  const field=(text,input)=>{const label=node("label",text);input.setAttribute("aria-label",text);label.append(input);return label;};
  const select=(label)=>{const s=node("select");s.append(new Option(label,""));return s;};
  panels.mountOverview = async (root,run,view,epoch,onSelection,onEvent,filterRoot=root) => {
    const axisMode=select("Rounds");axisMode.options[0].value="steps";axisMode.append(new Option("Simulation time","time"));
    axisMode.value=state.page?.axis_mode||"steps";
    let axis=decisionAxis(null,run.horizon,axisMode.value);
    const seconds=value=>axis.label(value,q.seconds);
    const timeValue=value=>axis.enabled?axis.input(value):q.timeValue(value);
    const timeMicros=(value,upper=false)=>axis.enabled?axis.boundary(value,upper):q.timeMicros(value);
    const current=()=>state.detailEpoch===epoch&&state.view===view;
    let generation=0,data=null,page=0,applied=null,sortKey="id",sortDirection=1;
    const history=[];
    let category="";
    const saved=state.page?.overview?.run===run.id?state.page.overview:{};
    const from=node("input"),to=node("input"),group=select("Group by policy"),cohort=select("All cohorts"),agent=select("All agents"),symbol=select("All subjects"),space=select("All spaces"),routine=node("input"),search=node("input");
    group.append(new Option("Group by information access","information"));group.value=saved.group_by||"";
    category=saved.category||"";routine.type="checkbox";routine.checked=saved.routine ?? run.presentation?.show_routine_by_default ?? true;
    from.value=timeValue(saved.start_us||0);to.value=timeValue(saved.end_us||run.horizon);search.type="search";search.placeholder="Search names, IDs, descriptions or metadata";
    for(const control of [from,to])control.oninput=()=>{delete control.dataset.display;};
    const bubbles=node("div",undefined,"category-bubbles");
    const scope=node("strong", "Full run", "range-scope"), controls=node("div",undefined,"activity-controls"),status=node("p","Loading overview…","muted"),histogram=node("div",undefined,"overview-bins"),groups=node("div",undefined,"run-outcomes"),agents=node("div"),signals=node("details"),note=node("p",undefined,"muted");
    histogram.setAttribute("role","group");histogram.setAttribute("aria-label","Aggregated event timeline");
    controls.append(field("Timeline axis",axisMode),field("Overview from · seconds",from),field("Overview through · seconds",to),button("Apply overview range",()=>load()),button("Full run",()=>load(true,[0,run.horizon])));
    const roundGroups=node("div",undefined,"task-round-groups");
    const filters=node("div",undefined,"activity-controls");filters.append(field("Group agents",group),field("Agent cohort",cohort),field("Selected agent",agent),field("Subject",symbol),field("Information space",space));
    const participantFilters=node("details",undefined,"participant-filters"),filterSummary=node("summary","Participant filters · all agents");
    participantFilters.append(filterSummary,filters);participantFilters.open=Boolean(saved.participant||saved.cohort||saved.symbol||saved.space);
    controls.append(field("Show routine events",routine));
    root.replaceChildren(field("Search agents",search),agents,signals,note);
    filterRoot.replaceChildren(scope,controls,participantFilters,status,roundGroups,bubbles,histogram);
    root.prepend(groups);
    if(filterRoot===root)root.append(field("Search agents",search),agents,signals,note);
    controls.append(button("Zoom out",()=>{if(!applied)return;const low=BigInt(applied.start_us),high=BigInt(applied.end_us),width=high-low+2n,horizon=BigInt(run.horizon);return load(true,[low>horizon?0n:low>width/2n?low-width/2n:0n,high+width/2n<horizon?high+width/2n:horizon]);}),button("Previous range",()=>{const previous=history.pop();if(!previous)return;return load(false,[previous.start_us,previous.end_us]);}));
    function populate(control,values,chosen){while(control.options.length>1)control.remove(1);for(const value of new Set([...values,...(chosen?[chosen]:[])]))control.append(new Option(value,value));control.value=chosen;}
    function inspectAgent(a){
      const dialog=node("dialog",undefined,"agent-profile"),title=node("h2",a.display_name||a.id),facts=node("dl",undefined,"event-facts");
      title.id="agent-profile-title";dialog.setAttribute("aria-labelledby",title.id);
      for(const [key,value] of [["Agent ID",a.id],["Policy",a.policy||"Not recorded"],...Object.entries(a.metadata||{})])facts.append(node("dt",key),node("dd",value));
      dialog.append(button("Close agent details",()=>dialog.close()),title,node("p",a.description||"No description recorded for this agent."),facts,
        node("p","Author-supplied context from this recorded run. Descriptions do not establish what an agent actually observed or did.","muted"));
      const config=(run.config_json?.actors||[]).find(config=>config.actor_id===a.id);
      if(config)dialog.append(q.evidenceDetails("Recorded agent configuration",config));
      else dialog.append(node("p","No agent configuration was recorded for this participant."));
      dialog.append(button("Filter activity to this agent",()=>{dialog.close();agent.value=a.id;return load();}));
      dialog.onclose=()=>dialog.remove();root.append(dialog);dialog.showModal();
    }
    function drawAgents(){
      const filtered=data.agents.filter(a=>(!agent.value||a.id===agent.value)&&(!cohort.value||a.cohort===cohort.value)&&[a.id,a.display_name,a.description,a.policy,...Object.entries(a.metadata||{}).flat()].join(" ").toLowerCase().includes(search.value.toLowerCase()));
      const value=a=>sortKey.startsWith("category:")?a.categories[sortKey.slice(9)]||0:a[sortKey]??0;
      filtered.sort((a,b)=>sortDirection*(["id","cohort","description"].includes(sortKey)?String(value(a)).localeCompare(String(value(b))):Number(value(a))-Number(value(b))));
      page=Math.min(page,Math.max(0,Math.ceil(filtered.length/20)-1));
      const table=node("table"),head=node("tr"),categories=Object.keys(data.categories).sort();
      for(const [key,title] of [["id","Agent"],["description","Description"],["cohort","Cohort"],["events","Event involvements"],["first_event_us","First activity"],["last_event_us","Last activity"],...categories.map(c=>["category:"+c,c])]){
        const th=node("th");th.setAttribute("aria-sort",sortKey===key?(sortDirection===1?"ascending":"descending"):"none");th.append(button(title,()=>{sortDirection=sortKey===key?-sortDirection:1;sortKey=key;drawAgents();}));head.append(th);
      }const header=node("thead");header.append(head);table.append(header);
      for(const a of filtered.slice(page*20,page*20+20)){const row=node("tr"),cell=node("td");cell.append(node("strong",a.display_name||a.id),button(a.id,()=>{agent.value=a.id;return load();}),button("Details",()=>inspectAgent(a)));cell.lastChild.setAttribute("aria-label",`Details for ${a.id}`);row.append(cell,node("td",a.description||"No description recorded","agent-description"),node("td",a.cohort),node("td",a.events),node("td",a.first_event_us==null?"None":seconds(a.first_event_us,run.horizon)),node("td",a.last_event_us==null?"None":seconds(a.last_event_us,run.horizon)),...categories.map(c=>node("td",a.categories[c]||0)));table.append(row);}
      agents.replaceChildren(node("p",`${filtered.length} agents · page ${page+1} · up to 20 shown`),table,button("Previous agents",()=>{page=Math.max(0,page-1);drawAgents();}),button("Next agents",()=>{page++;drawAgents();}));
      agents.className="table-wrap";
    }
    async function load(remember=true,range=null){
      const read=(control,upper=false)=>control.value===control.dataset.display?BigInt(control.dataset.time):timeMicros(control.value,upper);
      const start=range?BigInt(range[0]):read(from),end=range?BigInt(range[1]):read(to,true);if(end<start)throw new Error("Overview end must follow start.");
      const request=++generation;
      const chosen={participant:agent.value||(!data?saved.participant:"")||"",cohort:cohort.value||(!data?saved.cohort:"")||"",symbol:symbol.value||(!data?saved.symbol:"")||"",category,space:space.value||(!data?saved.space:"")||"",routine:routine.checked};
      // Keep pending query controls stable until the applied range and axis agree.
      // In particular, do not allow an edit under a stale unit label while an axis
      // change is still replacing the range inputs.
      const setPending=pending=>{
        filterRoot.setAttribute("aria-busy",String(pending));
        for(const control of filterRoot.querySelectorAll("input,select,button"))control.disabled=pending;
      };
      setPending(true);
      filterRoot.dispatchEvent(new CustomEvent("quorum:filtering",{detail:true}));
      try{
      status.textContent="Summarizing recorded evidence…";
      const response=await post("/run-overview",{run_id:run.id,view,start_us:String(start),end_us:String(end),axis_mode:axisMode.value,bins:40,group_by:group.value||"policy",...chosen});
      if(!current()||request!==generation)return;data=response.data;root.dataset.analysisLabel=data.presentation?.analysis_label||"Outcomes";
      axis=decisionAxis(data.decision_axis,run.horizon,axisMode.value);
      from.value=timeValue(start);to.value=timeValue(end);
      for(const [control,time] of [[from,start],[to,end]]){control.dataset.time=String(time);control.dataset.display=control.value;}
      for(const [control,name] of [[from,"Overview from"],[to,"Overview through"]]){const label=`${name} · ${axis.enabled?"round":"seconds"}`;control.setAttribute("aria-label",label);control.parentElement.firstChild.textContent=label;}
      roundGroups.replaceChildren();
      if(axis.count)roundGroups.append(node("p",`${axis.count} recorded decision rounds${axis.groups.length?` · ${axis.groups.length} task rounds`:""}. Events between decisions belong to the preceding round; exact times remain in evidence.`,"muted"));
      else roundGroups.append(node("p","No recorded decisions; showing simulation time.","muted"));
      if(axis.count&&axisMode.value==="steps"&&!axis.enabled)roundGroups.append(node("p","Decision timestamps overlap; showing time to avoid ambiguous round positions.","muted"));
      for(const group of axis.groups)roundGroups.append(button(group.label,()=>load(true,[group.start_us,group.end_us])));
      populate(agent,data.agents.map(a=>a.id),chosen.participant);populate(cohort,data.cohorts.map(c=>c.name),chosen.cohort);populate(symbol,data.symbols,chosen.symbol);populate(space,data.spaces,chosen.space);
      filterSummary.textContent="Participant filters · "+[chosen.participant||chosen.cohort||"all agents",chosen.symbol,chosen.space].filter(Boolean).join(" · ");
      bubbles.replaceChildren();for(const [name,count] of [["",Object.values(data.category_counts).reduce((a,b)=>a+b,0)],...Object.entries(data.category_counts)]){const b=button(`${name||"All events"} · ${count}`,()=>{category=name;return load();});b.setAttribute("aria-pressed",String(category===name));bubbles.append(b);}
      scope.textContent=start===0n&&end===BigInt(run.horizon)?`Full run · ${seconds(0)}–${seconds(run.horizon)}`:`Selected window · ${seconds(start)}–${seconds(end)} · full run ends at ${seconds(run.horizon)}`;
      symbol.parentElement.firstChild.textContent=data.presentation?.dimension_label||"Subject";
      symbol.setAttribute("aria-label",data.presentation?.dimension_label||"Subject");
      status.textContent=`${data.total} events · ${data.attention_count} attention records. Select a band to zoom; activity and charts follow the time window.`;
      histogram.replaceChildren();const histogramTooltip=q.chartTooltip(histogram);const max=Math.max(1,...data.bins.map(b=>b.count));
      for(const band of data.bins){const title=`${seconds(band.start_us,run.horizon)} to ${seconds(band.end_us,run.horizon)}: ${band.count} events, ${band.attention} attention records`,b=button("",()=>{return load(true,[band.start_us,band.end_us]);}),bar=node("progress");bar.max=max;bar.value=band.count;b.setAttribute("aria-label",title);histogramTooltip(b,[`Series: ${category||"All events"}`,`X · Time: ${seconds(band.start_us,run.horizon)} – ${seconds(band.end_us,run.horizon)}`,`Y · Count: ${band.count} events`,`Attention records: ${band.attention}`,"Select to zoom into this interval."]);b.append(bar,node("small",band.count),node("span",band.attention?"!":""));histogram.append(b);}
      groups.replaceChildren();for(const c of data.cohorts)groups.append(button(`${c.name} · ${c.agents} agents · ${c.events} involvements · range ${c.min_events}–${c.max_events}`,()=>{cohort.value=c.name;agent.value="";return load();}));
      drawAgents();signals.replaceChildren(node("summary",`Needs inspection · ${data.attention_count} records`));
      for(const signal of data.signals)signals.append(button(`${seconds(signal.sim_time_us,run.horizon)} · ${signal.label}`,async()=>{if(signal.id){const e=(await api(`/runs/${signal.source_run_id}/events/${signal.id}?${query({view})}`)).data;if(current())await onEvent(e);}else{from.value=timeValue(signal.sim_time_us);await load();}}));
      if(!data.signals.length)signals.append(node("p","No records match the declared attention rules in this selection."));note.textContent=data.note;
      const selection={start_us:String(start),end_us:String(end),axis_mode:axisMode.value,decision_axis:data.decision_axis,group_by:group.value||"policy",...chosen};
      if(remember&&applied&&(applied.start_us!==selection.start_us||applied.end_us!==selection.end_us))history.push(applied);
      applied=selection;
      const savedSelection={...selection};delete savedSelection.decision_axis;
      q.savePage({overview:{run:run.id,...savedSelection},axis_mode:axisMode.value});
      await onSelection(selection);
      }finally{if(current()&&request===generation){setPending(false);filterRoot.dispatchEvent(new CustomEvent("quorum:filtering",{detail:false}));}}
    }
    search.oninput=()=>{page=0;if(data)drawAgents();};
    axisMode.onchange=()=>{load(false,[applied?.start_us||0,applied?.end_us||run.horizon]).catch(failure);};
    group.onchange=()=>{cohort.value="";load().catch(failure);};cohort.onchange=()=>{agent.value="";load().catch(failure);};agent.onchange=symbol.onchange=space.onchange=routine.onchange=()=>load().catch(failure);
    await load();
    return {jump:async time=>{const start=BigInt(time),interval=BigInt(run.config_json?.engine?.decision_interval_us||1000000),end=start+interval-1n,horizon=BigInt(run.horizon);await load(true,[start,end<horizon?end:horizon]);}};
  };
  panels.mountExperimentOverview = async (root,id,current) => {
    root.replaceChildren(node("p","Summarizing arms across recorded seeds…","muted"));
    const data=(await api(`/experiments/${id}/overview`)).data;if(!current())return;
    const metric=select("Choose a metric"),body=node("div"),chart=node("div");
    for(const [i,m] of data.metrics.entries()){
      const related=data.metrics.filter(x=>(x.metric_key||x.key)===(m.metric_key||m.key));
      const context=related.length>1?` · ${m.horizon_us?formatSimTime(m.horizon_us):m.scope} · ${(m.arms||[]).join(", ")} · group ${i+1}`:"";
      metric.append(new Option(`${m.label} · ${m.display_units||m.units}${context}`,m.key));
    }
    const fold=node("section"),heading=node("div");
    heading.append(node("h3","Across all recorded repetitions"),node("span",`${data.runs} runs · ${data.seeds} seeds · ${data.arms.length} arms`));
    const methodology=node("details");methodology.append(node("summary","How these summaries are calculated"),node("p",data.note,"muted"));
    fold.append(heading,...(data.question?[node("p",data.question)]:[]),field("Compare outcome",metric),chart,body,methodology);root.replaceChildren(fold);
    const fmt=v=>v==null?"Unavailable":Number(v).toLocaleString(undefined,{maximumFractionDigits:2});
    function draw(){
      const m=data.metrics.find(m=>m.key===metric.value),table=node("table"),head=node("tr");
      for(const label of ["Arm","Runs / statuses","Missing seeds","Usable / excluded","Mean","SD","Min–max","Inspect"])head.append(node("th",label));table.append(head);body.replaceChildren(table);body.className="table-wrap";chart.replaceChildren();
      const selected=data.arms.map(a=>({arm:a.arm,...a.metrics[metric.value]})).filter(v=>v.n);
      const related=data.metrics.filter(x=>(x.metric_key||x.key)===(m?.metric_key||m?.key));
      const display=v=>v==null?"Unavailable":formatOutcome({value:v,units:m?.units,display_units:m?.display_units,display_divisor:m?.display_divisor});
      if(m?.description)chart.append(node("p",m.description));
      if(related.length>1){
        chart.append(node("p","Different recorded horizons, definitions or provenance. Results are separate; a numeric difference is not supported.","missing"));
        for(const group of related){
          const values=data.arms.filter(a=>a.metrics[group.key]).map(a=>{const v=a.metrics[group.key];return `${a.arm}: ${v.n?(group.units==="boolean"?`${fmt(v.mean*v.n)} of ${v.n}`:formatOutcome({value:v.mean,units:group.units,display_units:group.display_units,display_divisor:group.display_divisor})):"Unavailable"} (${v.n} usable, ${v.missing_or_duplicate} excluded)`;});
          chart.append(node("p",`${group.horizon_us?formatSimTime(group.horizon_us):group.scope} · ${values.join(" · ")}`));
        }
      }
      if(selected.length&&related.length===1&&m?.units!=="boolean"){
        const tooltip=q.chartTooltip(chart);
        const min=Math.min(...selected.map(v=>v.min)),max=Math.max(...selected.map(v=>v.max)),svg=document.createElementNS("http://www.w3.org/2000/svg","svg");svg.setAttribute("viewBox",`0 0 800 ${selected.length*45+35}`);svg.setAttribute("role","group");svg.setAttribute("aria-label","Outcome ranges by arm; line shows minimum to maximum, dot shows mean. Not a confidence interval.");
        const mark=(tag,attrs,text)=>{const e=document.createElementNS(svg.namespaceURI,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);if(text)e.textContent=text;svg.append(e);return e;};
        const x=v=>220+(v-min)/(max-min||1)*520;
        selected.forEach((v,i)=>{const y=25+i*45;mark("text",{x:5,y:y+4,fill:"#465469"},v.arm);mark("line",{x1:x(v.min),x2:x(v.max),y1:y,y2:y,stroke:"#254edb","stroke-width":4});const dot=mark("circle",{cx:x(v.mean),cy:y,r:5,fill:"#254edb",tabindex:0,role:"img"});
          dot.setAttribute("aria-label",`${v.arm}: ${display(v.mean)}`);
          tooltip(dot,[`Series: ${m?.label||"Outcome"}`,`Y · Arm: ${v.arm}`,`X · Mean: ${display(v.mean)}`,`Observed range: ${display(v.min)} – ${display(v.max)}`,`SD: ${fmt(v.sd)} · Usable runs: ${v.n}`,"Observed variation, not a confidence interval."]);});
        mark("text",{x:220,y:selected.length*45+20},`${display(min)}–${display(max)}`);chart.append(svg,node("p","Line: observed minimum–maximum. Dot: mean. This is variation across runs, not a confidence interval.","muted"));
      }
      for(const a of data.arms){const v=a.metrics[metric.value],row=node("tr"),links=node("td");
        for(const [title,run] of v?[["Representative",v.representative],["Lowest",v.lowest],["Highest",v.highest]]:a.examples.map(e=>[e.status,e.id]))if(run)links.append(button(title,()=>q.openRun(run)));
        row.append(node("td",a.arm||"Default"),node("td",`${a.runs} · ${Object.entries(a.statuses).map(([k,v])=>`${v} ${k}`).join(", ")}`),node("td",a.missing_seeds),node("td",v?`${v.n} / ${v.missing_or_duplicate}`:`0 / ${a.runs} (no compatible result)`),node("td",m?.units==="boolean"&&v?.n?`${fmt(v.mean*v.n)} of ${v.n}`:display(v?.mean)),node("td",m?.units==="boolean"?"—":display(v?.sd)),node("td",m?.units==="boolean"?"—":v?`${display(v.min)}–${display(v.max)}`:"Unavailable"),links);table.append(row);
      }
    }
    metric.onchange=draw;metric.disabled=!data.metrics.length;if(data.metrics.length)metric.value=data.metrics.find(m=>m.key===data.default_metric)?.key||data.metrics[0].key;draw();
    return data;
  };
}
