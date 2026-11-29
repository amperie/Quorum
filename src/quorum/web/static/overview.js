"use strict";
(() => {
  const {node, post, query, api, state, failure, seconds, timeValue, timeMicros} = window.quorum;
  const button=(text,fn)=>{const b=node("button",text);b.type="button";b.onclick=()=>Promise.resolve().then(fn).catch(failure);return b;};
  const field=(text,input)=>{const label=node("label",text);input.setAttribute("aria-label",text);label.append(input);return label;};
  const select=(label)=>{const s=node("select");s.append(new Option(label,""));return s;};
  window.mountOverview = async (root,run,view,epoch,onSelection,onEvent) => {
    const current=()=>state.detailEpoch===epoch&&state.view===view;
    let generation=0,data=null,page=0;
    const saved=state.page?.overview?.run===run.id?state.page.overview:{};
    const from=node("input"),to=node("input"),group=select("Group by policy"),cohort=select("All cohorts"),agent=select("All agents"),symbol=select("All symbols"),search=node("input");
    group.append(new Option("Group by information access","information"));group.value=saved.group_by||"";
    from.value=timeValue(saved.start_us||0);to.value=timeValue(saved.end_us||run.horizon);search.type="search";search.placeholder="Search agent IDs";
    const controls=node("div",undefined,"activity-controls"),status=node("p","Loading overview…","muted"),histogram=node("div",undefined,"overview-bins"),groups=node("div",undefined,"run-outcomes"),agents=node("div"),signals=node("details"),note=node("p",undefined,"muted");
    histogram.setAttribute("aria-label","Aggregated event timeline");
    controls.append(field("Overview from · seconds",from),field("Overview through · seconds",to),field("Group agents",group),field("Agent cohort",cohort),field("Selected agent",agent),field("Trading symbol",symbol),button("Apply overview range",()=>load()),button("Full run",()=>{from.value="0";to.value=timeValue(run.horizon);return load();}));
    root.replaceChildren(node("h3","Explore this run"),controls,status,histogram,groups,field("Search agents",search),agents,signals,note);
    function populate(control,values,chosen){while(control.options.length>1)control.remove(1);for(const value of new Set([...values,...(chosen?[chosen]:[])]))control.append(new Option(value,value));control.value=chosen;}
    function drawAgents(){
      const filtered=data.agents.filter(a=>(!cohort.value||a.cohort===cohort.value)&&a.id.toLowerCase().includes(search.value.toLowerCase()));
      page=Math.min(page,Math.max(0,Math.ceil(filtered.length/20)-1));
      const table=node("table"),head=node("tr");for(const title of ["Agent","Cohort","Event involvements","Trades","Decisions"])head.append(node("th",title));const header=node("thead");header.append(head);table.append(header);
      for(const a of filtered.slice(page*20,page*20+20)){const row=node("tr"),cell=node("td");cell.append(button(a.id,()=>{agent.value=a.id;return load();}));row.append(cell,node("td",a.cohort),node("td",a.events),node("td",a.categories.Trade||0),node("td",a.categories.Decision||0));table.append(row);}
      agents.replaceChildren(node("p",`${filtered.length} agents · page ${page+1} · up to 20 shown`),table,button("Previous agents",()=>{page=Math.max(0,page-1);drawAgents();}),button("Next agents",()=>{page++;drawAgents();}));
      agents.className="table-wrap";
    }
    async function load(){
      const request=++generation,start=timeMicros(from.value),end=timeMicros(to.value);if(end<start)throw new Error("Overview end must follow start.");
      const chosen={participant:agent.value||(!data?saved.participant:"")||"",cohort:cohort.value||(!data?saved.cohort:"")||"",symbol:symbol.value||(!data?saved.symbol:"")||""};
      status.textContent="Summarizing recorded evidence…";
      const response=await post("/run-overview",{run_id:run.id,view,start_us:String(start),end_us:String(end),bins:40,group_by:group.value||"policy",...chosen});
      if(!current()||request!==generation)return;data=response.data;
      populate(agent,data.agents.map(a=>a.id),chosen.participant);populate(cohort,data.cohorts.map(c=>c.name),chosen.cohort);populate(symbol,data.symbols,chosen.symbol);
      status.textContent=`${data.total} events · ${seconds(start,run.horizon)}–${seconds(end,run.horizon)} · ${data.attention_count} attention records. Select a band to zoom; charts and activity follow the range.`;
      histogram.replaceChildren();const max=Math.max(1,...data.bins.map(b=>b.count));
      for(const band of data.bins){const title=`${seconds(band.start_us,run.horizon)} to ${seconds(band.end_us,run.horizon)}: ${band.count} events, ${band.attention} attention records`,b=button("",()=>{from.value=timeValue(band.start_us);to.value=timeValue(band.end_us);return load();}),bar=node("progress");bar.max=max;bar.value=band.count;b.setAttribute("aria-label",title);b.title=title;b.append(bar,node("small",band.count),node("span",band.attention?"!":""));histogram.append(b);}
      groups.replaceChildren();for(const c of data.cohorts)groups.append(button(`${c.name} · ${c.agents} agents · ${c.events} involvements · range ${c.min_events}–${c.max_events}`,()=>{cohort.value=c.name;agent.value="";return load();}));
      drawAgents();signals.replaceChildren(node("summary",`Needs inspection · ${data.attention_count} records`));
      for(const signal of data.signals)signals.append(button(`${seconds(signal.sim_time_us,run.horizon)} · ${signal.label}`,async()=>{if(signal.id){const e=(await api(`/runs/${signal.source_run_id}/events/${signal.id}?${query({view})}`)).data;if(current())await onEvent(e);}else{from.value=timeValue(signal.sim_time_us);await load();}}));
      if(!data.signals.length)signals.append(node("p","No records match the declared attention rules in this selection."));note.textContent=data.note;
      const selection={start_us:String(start),end_us:String(end),group_by:group.value||"policy",...chosen};
      window.quorum.savePage({overview:{run:run.id,...selection}});
      await onSelection(selection);
    }
    search.oninput=()=>{page=0;if(data)drawAgents();};
    group.onchange=()=>{cohort.value="";load().catch(failure);};cohort.onchange=()=>{agent.value="";load().catch(failure);};agent.onchange=symbol.onchange=()=>load().catch(failure);
    await load();
    return {jump:async time=>{const start=BigInt(time),interval=BigInt(run.config_json?.engine?.decision_interval_us||1000000);from.value=timeValue(start);to.value=timeValue(start+interval-1n);await load();}};
  };
  window.mountExperimentOverview = async (root,id,current) => {
    root.replaceChildren(node("p","Summarizing arms across recorded seeds…","muted"));
    const data=(await api(`/experiments/${id}/overview`)).data;if(!current())return;
    const metric=select("Choose a metric"),body=node("div"),chart=node("div");
    for(const m of data.metrics)metric.append(new Option(`${m.label} · ${m.units} · ${m.scope}`,m.key));
    root.replaceChildren(node("h3","Across all recorded repetitions"),node("p",`${data.runs} runs · ${data.seeds} seeds · ${data.arms.length} arms`),field("Compare outcome",metric),chart,body,node("p",data.note,"muted"));
    const fmt=v=>v==null?"Unavailable":Number(v).toLocaleString(undefined,{maximumFractionDigits:3});
    function draw(){
      const m=data.metrics.find(m=>m.key===metric.value),table=node("table"),head=node("tr");
      for(const label of ["Arm","Runs / statuses","Missing seeds","Usable / excluded","Mean","SD","Min–max","Inspect"])head.append(node("th",label));table.append(head);body.replaceChildren(table);body.className="table-wrap";chart.replaceChildren();
      const selected=data.arms.map(a=>({arm:a.arm,...a.metrics[metric.value]})).filter(v=>v.n);
      if(selected.length){
        const min=Math.min(...selected.map(v=>v.min)),max=Math.max(...selected.map(v=>v.max)),svg=document.createElementNS("http://www.w3.org/2000/svg","svg");svg.setAttribute("viewBox",`0 0 800 ${selected.length*45+35}`);svg.setAttribute("role","img");svg.setAttribute("aria-label","Outcome ranges by arm; line shows minimum to maximum, dot shows mean. Not a confidence interval.");
        const mark=(tag,attrs,text)=>{const e=document.createElementNS(svg.namespaceURI,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);if(text)e.textContent=text;svg.append(e);};
        const x=v=>220+(v-min)/(max-min||1)*520;
        selected.forEach((v,i)=>{const y=25+i*45;mark("text",{x:5,y:y+4,fill:"#465469"},v.arm);mark("line",{x1:x(v.min),x2:x(v.max),y1:y,y2:y,stroke:"#254edb","stroke-width":4});mark("circle",{cx:x(v.mean),cy:y,r:5,fill:"#254edb"});});
        mark("text",{x:220,y:selected.length*45+20},`${fmt(min)}–${fmt(max)} ${m?.units||""}`);chart.append(svg,node("p","Line: observed minimum–maximum. Dot: mean. This is variation across runs, not a confidence interval.","muted"));
      }
      for(const a of data.arms){const v=a.metrics[metric.value],row=node("tr"),links=node("td");
        for(const [title,run] of v?[["Representative",v.representative],["Lowest",v.lowest],["Highest",v.highest]]:a.examples.map(e=>[e.status,e.id]))if(run)links.append(button(title,()=>window.quorum.openRun(run)));
        row.append(node("td",a.arm||"Default"),node("td",`${a.runs} · ${Object.entries(a.statuses).map(([k,v])=>`${v} ${k}`).join(", ")}`),node("td",a.missing_seeds),node("td",v?`${v.n} / ${v.missing_or_duplicate}`:"Unavailable"),node("td",fmt(v?.mean)),node("td",fmt(v?.sd)),node("td",v?`${fmt(v.min)}–${fmt(v.max)}`:"Unavailable"),links);table.append(row);
      }
      for(const pair of data.pairs.filter(p=>p.metric===metric.value))body.append(node("p",`${pair.treatment} minus ${pair.baseline}: ${pair.n} matched seeds; mean difference ${fmt(pair.mean_difference)}, range ${fmt(pair.min_difference)}–${fmt(pair.max_difference)} ${m?.units||""}. Descriptive, not a causal claim.`));
    }
    metric.onchange=draw;if(data.metrics.length)metric.value=data.metrics[0].key;draw();
  };
})();
