"use strict";
import { connectTimeline } from "./unified-timeline";
import { decisionAxis } from "../decision-axis";
export default function register(q, panels) {
  const {node, api, post, query, state, failure, timeMicros, timeValue, seconds} = q;
  const button = (text, fn) => {const b=node("button",text);b.type="button";b.onclick=()=>Promise.resolve().then(fn).catch(failure);return b;};
  const field = (text, control) => {const label=node("label",text);control.setAttribute("aria-label",text);label.append(control);return label;};
  const select = text => {const s=node("select");s.append(new Option(text,""));return s;};
  panels.mountStateChanges = async (root,run,view,epoch) => {
    const response=await api(`/runs/${run.id}/state-summary?${query({view})}`);
    if(state.detailEpoch!==epoch||state.view!==view)return;
    const data=response.data, actor=select("All participants"), unchanged=node("input"), body=node("tbody"), table=node("table"), header=node("tr");
    unchanged.type="checkbox";
    for(const name of new Set(data.facts.map(f=>f.subject).filter(Boolean)))actor.append(new Option(name,name));
    for(const title of ["Participant","Fact","Initial","Latest recorded","Change last observed in snapshot"])header.append(node("th",title));
    const head=node("thead");head.append(header);table.append(head,body);
    const draw=()=>{body.replaceChildren();for(const fact of data.facts){if(actor.value&&fact.subject!==actor.value||!unchanged.checked&&!fact.changed&&fact.before!=null&&fact.after!=null)continue;
      const row=node("tr");row.append(node("td",fact.subject||"World"),node("td",fact.label),node("td",fact.before??"Unavailable"),node("td",fact.after??"Unavailable"),node("td",fact.changed_at_us==null?"Not recorded":seconds(fact.changed_at_us,run.horizon)));body.append(row);}
      if(!body.children.length){const row=node("tr"),cell=node("td",data.facts.length?"No changed facts in this selection. Show unchanged facts to inspect the recorded state.":"No state projection is declared for this recorded scenario/version.");cell.colSpan=5;row.append(cell);body.append(row);}};
    actor.onchange=unchanged.onchange=draw;
    const wrap=node("div",undefined,"table-wrap"), controls=node("div",undefined,"activity-controls");wrap.append(table);
    controls.append(field("State participant",actor),field("Show unchanged facts",unchanged));
    root.replaceChildren(node("h3","What changed during this run"),node("p",data.note,"muted"));
    if(data.initial_time_us!=null&&data.latest_time_us!=null)root.append(node("p",`${seconds(data.initial_time_us,run.horizon)} → ${seconds(data.latest_time_us,run.horizon)}`,"muted"));
    root.append(controls,wrap);draw();
  };
  panels.mountActivity = async (root, run, view, epoch, initialSelection = null, analysisOnly = false) => {
    const current=()=>state.detailEpoch===epoch&&state.view===view;
    let generation=0, picked=0, observationSelection=0, cursor=null, loaded=false, busy=false, anchor=null, savedScroll=0, appliedRange=null, appliedFilters={}, totalMatches=0, totalEvents=0, linked=analysisOnly?{analysis:"true"}:{};
    let axis=decisionAxis(initialSelection?.decision_axis,run.horizon,initialSelection?.axis_mode);
    const rows=new Map(), groups=new Map(), horizon=run.horizon, format=t=>axis.label(t,seconds);
    const controls=node("div",undefined,"activity-controls"), actor=select("All participants"), category=select("All categories"), space=select("All spaces");
    const routine=node("input"), from=node("input"), to=node("input"), jump=node("input");
    routine.type="checkbox";from.value="0";to.value=timeValue(horizon);jump.value="0";
    for(const input of [from,to,jump]) input.inputMode="decimal";
    for(const a of run.config_json?.actors||[]) actor.append(new Option(a.actor_id,a.actor_id));
    const status=node("p","Loading recorded activity…","muted"), feed=node(analysisOnly?"div":"ol",undefined,"activity-feed"), panel=node("aside",undefined,"activity-panel");
    const overview=node("div",undefined,"activity-overview");overview.setAttribute("aria-label","Loaded activity overview");
    const snapshots=node("section",undefined,"snapshot-markers");snapshots.setAttribute("aria-label","Recorded world snapshots");
    overview.hidden=true;
    panel.setAttribute("aria-label","Interaction detail");panel.hidden=true;
    const layout=node("div",undefined,"activity-layout"), column=node("div"), more=button("Next activity page",()=>load(true));
    column.append(feed,more,button("First activity page",()=>load(false)));layout.append(column,panel);
    controls.append(field("Participant activity",actor),field("Event category",category),field("Timeline information space",space),field("Timeline routine events",routine),
      field("From · seconds",from),field("Through · seconds",to),button("Apply time range",()=>load(false)),field("Jump to · seconds",jump),button("Jump to time",async()=>{from.value=jump.value;await load(false);}));
    root.replaceChildren(node("h3",analysisOnly?"Recorded outcomes over time":"Run timeline"),node("p",analysisOnly?"Select an outcome to inspect its recorded evidence.":"Follow the rail from top to bottom. Hover or focus a marker to highlight its event card; click it to focus the card. Select a card to inspect recorded evidence. Spacing follows card content, not elapsed time. Participant filters show involvement, not everything that participant knew.","muted"),controls,snapshots,status,overview,layout);
    snapshots.hidden=analysisOnly;
    if(initialSelection)controls.hidden=true;
    function addOption(control,value){if(value&&![...control.options].some(o=>o.value===value))control.append(new Option(value,value));}
    function draw(){
      let shown=0,lastRound=null;
      overview.replaceChildren(node("small","Loaded activity · select a time band to scroll"));
      const bands=new Map();
      for(const group of groups.values()){
        const matching=group.events;
        group.element.hidden=!matching.length;if(!matching.length)continue;shown++;
        const primary=[...matching].sort((a,b)=>(b.presentation?.priority||0)-(a.presentation?.priority||0))[0];
        const p=primary.presentation, summary=group.summary;
        summary.replaceChildren(node("time",format(primary.sim_time_us)),node("strong",p?.title||primary.type));
        summary.title=`Recorded time: ${seconds(primary.sim_time_us,horizon)}`;
        group.preview.replaceChildren(node("span",p?.category||"Other","activity-category"),node("span",p?.scope||"Researcher evidence","muted"));
        const facts=Object.entries(p?.fields||{}).slice(0,4).map(([k,v])=>`${k}: ${v}`).join(" · ");
        if(facts)group.preview.append(node("p",facts));
        const round=axis.groups.find(r=>BigInt(primary.sim_time_us)>=BigInt(r.start_us)&&BigInt(primary.sim_time_us)<=BigInt(r.end_us));
        if(round&&round!==lastRound){group.preview.prepend(node("h4",round.label));lastRound=round;}
        if(group.events.length>1)group.preview.append(node("small",`${group.events.length} linked records in this interaction`));
        if(primary.inherited)group.preview.append(node("small","Recorded in an ancestor run"));
        summary.onclick=()=>choose(primary,summary).catch(failure);
        const band=Number(BigInt(primary.sim_time_us)*20n/(BigInt(horizon)||1n));
        if(!bands.has(band))bands.set(band,{first:summary,time:primary.sim_time_us,count:0});bands.get(band).count++;
      }
      if(!analysisOnly)connectTimeline(feed,groups,q);
      if(analysisOnly){
        const table=node("table"),head=node("tr"),fields=[...new Set([...rows.values()].flatMap(e=>Object.keys(e.presentation?.fields||{})))];
        for(const title of [axis.enabled?"Decision step":"Time","Recorded outcome",...fields])head.append(node("th",title));table.append(head);
        for(const e of rows.values()){const row=node("tr"),cell=node("td");cell.append(button(e.presentation?.title||e.type,()=>choose(e)));row.append(node("td",format(e.sim_time_us)),cell,...fields.map(k=>node("td",e.presentation?.fields?.[k]??"—")));table.append(row);}
        feed.replaceChildren(table);feed.classList.add("table-wrap");
      }
      for(const band of bands.values())overview.append(button(`${format(band.time)} · ${band.count}`,()=>{band.first.scrollIntoView({block:"center"});band.first.focus({preventScroll:true});}));
      status.textContent=`${appliedRange?`Range ${format(appliedRange[0])}–${format(appliedRange[1])}. `:""}${totalMatches} matching events out of ${totalEvents} · ${shown} interactions shown · ${rows.size} matches loaded${cursor?" · more matches available":" · all matches loaded"}. Filters search the entire selected range.`;
      if(!shown&&loaded)status.textContent+=" No matching activity in this range.";
    }
    async function load(append){
      if(append&&busy)return;
      const [low,high]=append&&appliedRange?appliedRange:[timeMicros(from.value),timeMicros(to.value)];if(high<low)throw new Error("End time must follow start time.");
      const filters=append?appliedFilters:{...linked,participant:actor.value,category:category.value,space:space.value,routine:String(routine.checked)};
      const request=++generation;busy=true;more.disabled=true;
      status.textContent=append?"Loading more recorded activity…":"Loading the selected time range…";
      if(!append)for(const group of groups.values())group.summary.disabled=true;
      try{
        const response=await api(`/runs/${run.id}/activity?${query({view,filters,start_us:String(low),end_us:String(high),limit:50,cursor:append?cursor:null})}`);
        if(!current()||request!==generation)return;
        rows.clear();groups.clear();feed.replaceChildren();
        if(!append){++picked;panel.hidden=true;q.savePage({event:null});cursor=null;loaded=false;}
        appliedRange=[low,high];
        appliedFilters=filters;totalMatches=response.page.total_matches;totalEvents=response.page.total_events;
        const markers=response.page.snapshots||[];
        snapshots.replaceChildren(node("strong",`${markers.length} recorded world snapshots · full run`),node("p","Snapshot times are independent of activity filters. Agent observations are separate; state between snapshots is not reconstructed.","muted"));
        const markersList=node("div",undefined,"activity-links");snapshots.append(markersList);
        for(const marker of markers)markersList.append(button(`${marker.label} · ${format(marker.sim_time_us)} · commit ${marker.commit_seq}${marker.run_id!==run.id?" · ancestor":""}`,async()=>{
          const selection=++picked,content=node("section");panel.hidden=false;
          panel.replaceChildren(button("Close detail",()=>{++picked;panel.hidden=true;}),content);
          await inspectWorld(marker,content,selection);
          if(current()&&selection===picked)panel.scrollIntoView({block:"nearest"});
        }));
        for(const [key,control] of [["participant",actor],["category",category],["space",space]]){
          const chosen=control.value;while(control.options.length>1)control.remove(1);
          for(const value of response.page.facets[key])addOption(control,value);addOption(control,chosen);control.value=chosen;
        }
        for(const e of response.data){
          const identity=`${e.source_run_id}:${e.id}`;if(rows.has(identity))continue;rows.set(identity,e);
          addOption(category,e.presentation?.category||"Other");addOption(space,e.presentation?.space||e.space_id);
          for(const participant of e.presentation?.participants||[])addOption(actor,participant);
          const key=e.presentation?.group?`${e.source_run_id}:${e.commit_seq}:${e.presentation.group}`:identity;
          let group=groups.get(key);
          if(!group){const element=node("li",undefined,"activity-card"),summary=button("",()=>{}),preview=node("div",undefined,"activity-preview");element.append(summary,preview);feed.append(element);group={element,summary,preview,events:[]};groups.set(key,group);}
          group.events.push(e);
        }
        cursor=response.page.next_cursor;loaded=true;more.hidden=!cursor;draw();
      }catch(error){if(current()&&request===generation)status.textContent="Could not load activity. Retry the time range or load more; previously loaded entries are retained.";throw error;}
      finally{if(request===generation){busy=false;more.disabled=false;for(const group of groups.values())group.summary.disabled=false;}}
    }
    async function choose(event,sourceButton){
      const selection=++picked;
      ++observationSelection;
      if(panel.hidden||sourceButton&&sourceButton!==anchor)savedScroll=window.scrollY;
      anchor?.setAttribute("aria-pressed","false");
      anchor=sourceButton||anchor;
      anchor?.setAttribute("aria-pressed","true");
      const close=button("Close detail",()=>{++picked;panel.hidden=true;q.savePage({event:null});anchor?.setAttribute("aria-pressed","false");anchor?.focus({preventScroll:true});window.scrollTo({top:savedScroll});});
      panel.hidden=false;panel.replaceChildren(close,node("p","Loading recorded interaction…"));
      panel.scrollTop=0;
      try{
        const response=await api(`/runs/${event.source_run_id||event.run_id}/interactions/${event.id}?${query({view})}`);
        if(!current()||selection!==picked)return;
        const data=response.data;
        q.savePage({event:{id:event.id,run:event.source_run_id||event.run_id}});
        panel.replaceChildren(close,q.eventSummary(data.event,horizon));
        if(data.publication){
          const context=node("details",undefined,"publication-context");
          context.append(node("summary","Original publication and technical evidence"),node("p","Published earlier; the delivery outcome and message content are shown above.","muted"),q.eventSummary(data.publication,horizon));
          panel.append(context);
        }
        panel.append(node("p",data.grouping_note,"muted"));
        if(Object.keys(data.outcome||{}).length){
          const reason=data.outcome.reason_code||"";
          const explanations={too_many_orders:"Open-order limit reached. Cancel an existing order or replace it instead of submitting another.",portfolio_position_limit:"Position limit reached, including shares reserved by outstanding buy orders. Reduce or cancel those orders before buying more.","negative available or reserved resources":"Insufficient unreserved cash or shares. Existing orders may already reserve those resources."};
          panel.append(node("p",data.outcome.accepted?"Action accepted":"Action rejected"),node("p",explanations[reason]||reason));
          if(explanations[reason])panel.append(node("small",`Recorded reason: ${reason}`,"muted"));
        }
        const others=data.events.filter(e=>e.id!==data.event.id);
        if(others.length){const related=node("details");related.append(node("summary",`${others.length} other record${others.length===1?"":"s"} in this transition`));
          for(const e of others)related.append(q.eventSummary(e,horizon));panel.append(related);}
        const navigation=node("div",undefined,"activity-links");
        if(data.previous_decision)navigation.append(button("Previous recorded decision",()=>choose(data.previous_decision,anchor)));
        if(data.publication)navigation.append(button("Original publication",()=>choose(data.publication,anchor)));
        if(data.publication_note)panel.append(node("p",data.publication_note,"muted"));
        const participants=new Set([...(data.event.presentation?.participants||[]),...(data.publication?.presentation?.participants||[]),...(data.command.actor_id?[data.command.actor_id]:[])]);
        const observation=node("section");
        navigation.append(button("Recorded world snapshot",()=>inspectWorld(event,observation,selection)),
          button("Recorded information-space snapshot",()=>inspectWorld(event,observation,selection,true)));
        for(const participant of participants)navigation.append(button(`Recorded observations for ${participant}`,()=>inspectAgent(event,participant,observation,selection)));
        panel.append(navigation,observation);
        if(data.models.length){
          panel.append(node("h4","Recorded model decisions"));
          for(const m of data.models){
            const box=node("section",undefined,"model-decision");box.append(node("h4",`${m.call.actor_id} · ${m.call.status}`));
            if(m.presentation)box.append(q.eventSummary({type:"Model result",sim_time_us:event.sim_time_us,presentation:m.presentation},horizon));
            else if(Object.keys(m.output||{}).length)box.append(node("pre",JSON.stringify(m.output,null,2)));
            if(m.call.status!=="success")box.append(node("p","No successful model decision was recorded for this attempt.","missing"));
            const reasoning=node("p");reasoning.textContent=m.output?.reasoning||"Not recorded for this response.";
            box.append(node("h4","Model-reported reasoning"),reasoning);
            for(const [title,text] of [["Instruction and observations sent to the model",m.prompt],["Response returned by the model",m.response]]){
              const block=node("details");block.append(node("summary",title),node("pre",String(text??"Unavailable")));box.append(block);
            }
            box.append(q.evidenceDetails("Technical model record",m.call));panel.append(box);
          }
        }else panel.append(node("p","No model call is attached to this interaction."+(data.previous_decision?" Use the previous decision to inspect earlier model evidence.":""),"muted"));
        panel.append(q.evidenceDetails("Technical transition record",data.raw_commit));
        if(window.innerWidth<900)panel.scrollIntoView({block:"start"});
      }catch(error){if(current()&&selection===picked)panel.replaceChildren(close,node("p",`Could not load interaction: ${error.message}`));throw error;}
    }
    async function inspectAgent(event,participant,target,selection){
      const requested=++observationSelection;
      target.replaceChildren(node("p","Loading recorded agent observations…"));
      const source=event.source_run_id||event.run_id;
      let response;
      try{response=await post("/inspection",{run_ids:[source],view,time_us:event.sim_time_us,phase:event.phase,through_commits:{[source]:event.commit_seq},perspective:"agent",subject_id:participant});}
      catch(error){if(current()&&selection===picked&&requested===observationSelection)target.replaceChildren(node("p",`Could not load agent observations: ${error.message}. Select the participant to retry.`));throw error;}
      if(!current()||selection!==picked||requested!==observationSelection)return;
      const row=response.data[0];target.replaceChildren(node("h4",`Recorded observations for ${participant}`));
      const exact=row.observation && row.observation.run_id===source && String(row.observation.commit_seq ?? row.observation.seq)===String(event.commit_seq);
      target.append(node("p",row.observation?`Recorded input at ${format(row.observation.sim_time_us)} · commit ${row.observation.commit_seq ?? row.observation.seq}. Selected interaction: ${format(event.sim_time_us)} · commit ${event.commit_seq}. This is recorded input, not a complete account of the participant's knowledge.`:row.reason,"muted"));
      if(row.observation&&!exact){
        target.append(node("p","No agent input was recorded for this selected transition. The earlier observation does not include subsequent deliveries or changes.","missing"));
        const older=node("details");older.append(node("summary","Show earlier recorded observations"));target.append(older);target=older;
      }
      if(row.presentation)target.append(q.eventSummary({type:"Agent observations",sim_time_us:row.observation.sim_time_us,presentation:row.presentation},horizon));
      else target.append(node("p",row.state==null?"No recorded agent view is available at this boundary. A delivery record alone does not reconstruct the agent's full view.":"No compact observation projection is available for this pack."));
      if(row.changes){target.append(node("h4","Changes in comparable recorded facts"),node("p",row.changes_note,"muted"));
        for(const change of row.changes)target.append(node("p",`${change.label}: ${change.before} → ${change.after}`));
        if(!row.changes.length)target.append(node("p","No changed comparable facts were recorded."));}
      if(row.state!=null)target.append(q.evidenceDetails("Full recorded agent observations",row.state));
    }
    async function inspectWorld(event,target,selection,showSpaces=false){
      const requested=++observationSelection, source=event.source_run_id||event.run_id;
      target.replaceChildren(node("p","Loading recorded world evidence…"));
      let response;
      try{response=await post("/inspection",{run_ids:[source],view,time_us:event.sim_time_us,phase:event.phase,through_commits:{[source]:event.commit_seq},perspective:"researcher"});}
      catch(error){if(current()&&selection===picked&&requested===observationSelection)target.replaceChildren(node("p",`Could not load world evidence: ${error.message}. Select the link to retry.`));throw error;}
      if(!current()||selection!==picked||requested!==observationSelection)return;
      const row=response.data[0];
      target.replaceChildren(node("h4",showSpaces?"Recorded information-space snapshot":"Recorded world snapshot"));
      const exact=row.observation && String(row.observation.commit_seq ?? row.observation.seq)===String(event.commit_seq) && row.observation.run_id===source;
      if(row.observation && !exact){
        target.append(node("p",`Exact state for this event is unavailable. The latest recorded snapshot is from ${format(row.observation.sim_time_us)}; the selected event is at ${format(event.sim_time_us)}. Trades and other changes after that snapshot are not reflected.`,"missing"));
        const older=node("details");older.append(node("summary","Show earlier snapshot (not state at this event)"));target.append(older);target=older;
      }
      target.append(node("p",row.observation?`Researcher-only snapshot recorded at ${format(row.observation.sim_time_us)}. ${exact?"State after the selected committed transition; events within that transition share this boundary.":"Historical state only; no replay reconstruction was performed."}`:row.reason,"muted"));
      if(row.state==null)return;
      if(!showSpaces){
        for(const fact of row.facts||[])target.append(node("p",`${fact.subject||"World"} · ${fact.label}: ${fact.value}`));
        if(!row.facts?.length)target.append(node("p","No compact world-state projection is available for this snapshot."));
      }
      const links=node("div",undefined,"activity-links"), content=node("section");
      for(const space of row.spaces||[])links.append(button(`Space: ${space.name}`,()=>{
        content.replaceChildren(node("h4",space.name),node("p",`${space.kind} · Readers: ${space.readers.join(", ")||"none"} · Writers: ${space.writers.join(", ")||"none"}`));
        content.append(node("p",space.available?`${space.count} recorded projections. Showing up to 20 latest. Publication or scheduled availability does not prove delivery to an agent.`:"No information-space state was recorded in this snapshot; only configured access is shown."));
        for(const message of space.messages)content.append(q.eventSummary({type:"Projected information",sim_time_us:message.available_at,presentation:message.presentation},horizon));
      }));
      if(!row.spaces?.length)target.append(node("p","This run has no named information spaces configured. Agent views show the recorded public and private delivery channels."));
      target.append(links,content,q.evidenceDetails("Full recorded world snapshot",row.state));
    }
    actor.onchange=category.onchange=space.onchange=routine.onchange=()=>load(false).catch(failure);
    if(initialSelection){category.value="";addOption(category,initialSelection.category);category.value=initialSelection.category||"";addOption(space,initialSelection.space);space.value=initialSelection.space||"";routine.checked=initialSelection.routine!==false;from.value=timeValue(initialSelection.start_us);to.value=timeValue(initialSelection.end_us);addOption(actor,initialSelection.participant);actor.value=initialSelection.participant;linked={analysis:analysisOnly?"true":undefined,cohort:initialSelection.cohort,group_by:initialSelection.group_by,symbol:initialSelection.symbol};}
    await load(false);
    async function filter(selection){
      axis=decisionAxis(selection.decision_axis,run.horizon,selection.axis_mode);
      addOption(category,selection.category);category.value=selection.category||"";addOption(space,selection.space);space.value=selection.space||"";routine.checked=selection.routine!==false;
      from.value=timeValue(selection.start_us);to.value=timeValue(selection.end_us);addOption(actor,selection.participant);actor.value=selection.participant;
      linked={analysis:analysisOnly?"true":undefined,cohort:selection.cohort,group_by:selection.group_by,symbol:selection.symbol};
      const desired={...linked,participant:actor.value,category:category.value,space:space.value,routine:String(routine.checked)};
      if(loaded&&!busy&&appliedRange?.map(String).join(":")===[selection.start_us,selection.end_us].join(":")&&JSON.stringify(desired)===JSON.stringify(appliedFilters)){draw();return;}
      await load(false);
    }
    return {choose,refresh:()=>load(false),filter,jump:async time=>{from.value=jump.value=timeValue(time);await load(false);root.scrollIntoView({block:"start"});}};
  };
}
