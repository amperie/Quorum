"use strict";
(() => {
  const {state,$,node,api,query,loadRuns,savePage,failure,limit} = window.quorum;
  let generation=0, screen="runs", experimentCursor=null;
  const button=(text,action)=>{const b=node("button",text);b.type="button";b.onclick=()=>Promise.resolve().then(action).catch(failure);return b;};
  const crumb=(items)=>{items.at(-1)?.setAttribute("aria-current","page");$("breadcrumbs").replaceChildren(...items.flatMap((item,i)=>[...(i?[node("span","/", "muted")]:[]),item]));};
  function layout(mode) {
    screen=mode; ++generation;
    $("navigation").hidden=mode==="runs";
    $("run-browser").hidden=mode==="experiments";
    $("workspace-title").textContent=mode==="experiments"?"Experiments":mode==="experiment"?"Experiment overview":"All runs";
    $("browse-experiments").setAttribute("aria-pressed",String(mode!=="runs"));
    $("all-runs").setAttribute("aria-pressed",String(mode==="runs"));
  }
  window.showRunList=()=>{
    layout("runs");$("story").hidden=true;
    crumb([node("span","All runs")]);
  };
  async function experiments(append=false) {
    if(!append){
      layout("experiments");++state.listEpoch;++state.detailEpoch;
      state.experiment="";state.arm="";state.active=null;state.view=null;state.runs=[];state.selected.clear();window.quorum.selection();
      $("story").hidden=$("detail").hidden=$("comparison").hidden=true;
      window.dispatchEvent(new Event("quorum:runs-loading"));
      savePage({screen:"experiments",experiment:"",arm:"",run:null,comparison:null});
      crumb([node("span","Experiments")]);
      $("scope-label").textContent="Choose an experiment, explore its arms, then inspect a run. Experiments remain after their runs are deleted.";
      $("navigation").replaceChildren(node("p","Loading experiments…","muted"));
      $("breadcrumbs").scrollIntoView({block:"start"});
    }
    const epoch=generation;
    const result=await api(`/experiments?${query({limit:limit(),cursor:append?experimentCursor:null,descending:true})}`,{cache:"no-store"});
    if(epoch!==generation)return;
    if(!append)$("navigation").replaceChildren();
    $("navigation").querySelector(".more-experiments")?.remove();
    for(const item of result.data){
      const card=node("article",undefined,"experiment-card");
      card.append(button(item.name,()=>window.openExperiment(item.id)),node("p",item.description),node("small",item.scenario,"muted"));
      $("navigation").append(card);
    }
    experimentCursor=result.page.next_cursor;
    if(experimentCursor){const more=button("More experiments",()=>experiments(true));more.className="more-experiments";$("navigation").append(more);}
    else if(!$("navigation").children.length)$("navigation").append(node("p","No recorded experiments."));
  }
  window.openExperiment=async(id,arm="")=>{
    state.experiment=id;state.arm=arm;$("filters").reset();layout("experiment");
    if($("filter-arm"))$("filter-arm").value=arm;
    savePage({screen:"experiment",arm,experiment:id});
    await loadRuns();
    $("breadcrumbs").scrollIntoView({block:"start"});
  };
  async function renderExperiment() {
    const epoch=++generation,id=state.experiment;
    $("navigation").hidden=false;$("navigation").replaceChildren(node("p","Loading arms and runs…","muted"));
    let data;
    try {({data}=await api(`/experiments/${id}/navigation`,{cache:"no-store"}));}
    catch(error){if(epoch!==generation)return;$("navigation").replaceChildren(node("p",error.message,"missing"));throw error;}
    if(epoch!==generation||screen!=="experiment"||state.experiment!==id)return;
    const experiment=data.experiment,arms=data.arms;
    $("workspace-title").textContent=experiment.name;
    $("scope-label").textContent=experiment.description;
    crumb([button("Experiments",()=>experiments()),button(experiment.name,()=>window.openExperiment(id)),...(state.arm?[node("span",arms.find(a=>a.key===state.arm)?.label||state.arm)]:[])]);
    const root=$("navigation"),cards=node("div",undefined,"arm-cards");root.replaceChildren(node("h2","Arms · conditions being tested"),cards);
    for(const arm of arms){
      const runs=data.runs.filter(r=>r.arm===arm.key),card=node("article",undefined,"experiment-card");
      const select=button(arm.label,()=>window.openExperiment(id,arm.key));select.setAttribute("aria-pressed",String(state.arm===arm.key));
      card.append(select,node("p",arm.description),node("small",`${runs.length} current runs · ${runs.filter(r=>r.status==="completed").length} completed`));cards.append(card);
    }
    if(!data.runs.length){root.append(node("p","No current runs. Runs may not have been recorded yet or may have been deleted."));return;}
    root.append(node("h3","Runs by repetition and arm"),node("p","Each row is an episode and seed. Missing cells mean no current recorded run; multiple runs remain separate. Select two arms to compare matching runs.","muted"));
    const controls=node("div",undefined,"hierarchy-controls"),baseline=node("select"),treatment=node("select");
    for(const [title,select] of [["Baseline arm",baseline],["Comparison arm",treatment]]){
      const label=node("label",title);select.setAttribute("aria-label",title);
      for(const arm of arms)select.append(new Option(arm.label,arm.key));label.append(select);controls.append(label);
    }
    if(arms.length>1)treatment.value=arms[1].key;
    const wrap=node("div",undefined,"table-wrap hierarchy-matrix");root.append(controls,wrap);
    const repetitions=new Map();
    for(const run of data.runs){const key=JSON.stringify([run.episode_id,run.continuation_seed]);if(!repetitions.has(key))repetitions.set(key,[]);repetitions.get(key).push(run);}
    function matrix(){
      const table=node("table"),head=node("tr");head.append(node("th","Repetition / seed"));
      arms.forEach(a=>head.append(node("th",a.label)));head.append(node("th","Compare selected arms"));table.append(head);
      for(const runs of repetitions.values()){
        const row=node("tr"),first=runs[0];row.append(node("th",`${first.episode_key} · seed ${first.continuation_seed}`));
        for(const arm of arms){const cell=node("td"),matches=runs.filter(r=>r.arm===arm.key);
          if(!matches.length)cell.append(node("span","No recorded run","muted"));
          for(const run of matches){const entry=node("div",undefined,"hierarchy-run");entry.append(button(run.name||`Seed ${run.continuation_seed}`,()=>window.quorum.openRun(run.id)),node("span",run.status,"badge "+run.status),node("p",run.description));const efficiency=window.quorum.runEfficiency(run);if(efficiency)entry.firstChild.after(efficiency);cell.append(entry);}
          row.append(cell);
        }
        const a=runs.filter(r=>r.arm===baseline.value),b=runs.filter(r=>r.arm===treatment.value),cell=node("td");
        const compare=button("Compare matching runs",()=>window.compareRuns([a[0].id,b[0].id]));
        compare.disabled=baseline.value===treatment.value||a.length!==1||b.length!==1||!window.compareRuns;
        cell.append(compare);if(compare.disabled)cell.append(node("small","Choose different arms with exactly one run each."));row.append(cell);table.append(row);
      }
      wrap.replaceChildren(table);
    }
    baseline.onchange=treatment.onchange=matrix;matrix();
    root.append(button("Show all runs in this experiment",()=>window.openExperiment(id)));
  }
  window.mountRunNavigation=async(run,epoch)=>{
    let data,partial=false;
    try {({data}=await api(`/experiments/${run.experiment_id}/navigation`,{cache:"no-store"}));}
    catch(error){
      if(![400,413].includes(error.status))throw error;
      const experiment=(await api(`/experiments/${run.experiment_id}`)).data;
      data={experiment:{...experiment,description:experiment.config_json?.description||"No description recorded."},arms:[],runs:[]};partial=true;
    }
    if(epoch!==state.detailEpoch||state.active!==run.id)return;
    const arm=data.arms.find(a=>a.key===run.arm),current=data.runs.find(r=>r.id===run.id);
    crumb([button("Experiments",()=>experiments()),button(data.experiment.name,()=>window.openExperiment(run.experiment_id)),button(arm?.label||run.arm,()=>window.openExperiment(run.experiment_id,run.arm)),node("span",`${run.name||"Run"} · seed ${run.continuation_seed}`)]);
    $("run-hierarchy")?.remove();
    const block=node("section",undefined,"run-hierarchy");block.id="run-hierarchy";
    block.append(button(`Experiment: ${data.experiment.name}`,()=>window.openExperiment(run.experiment_id)),node("p",data.experiment.description),node("h3",`Arm: ${arm?.label||run.arm}`),node("p",arm?.description||"No arm description recorded."),node("p",current?.description||run.config_json?.description||"No run description recorded."));
    const select=node("select"),label=node("label","Switch run");select.setAttribute("aria-label","Switch run");
    for(const entry of data.runs){const name=data.arms.find(a=>a.key===entry.arm)?.label||entry.arm;select.append(new Option(`${name} · ${entry.episode_key} · seed ${entry.continuation_seed} · ${entry.name} · ${entry.status}`,entry.id));}
    select.value=run.id;select.onchange=()=>window.quorum.openRun(select.value).catch(failure);label.append(select);block.append(label);
    $("run-description").after(block);
    if(partial){label.remove();block.append(node("p","This experiment exceeds the navigation size limit. Use All runs and filters to switch runs."));}
  };
  window.restoreNavigation=async page=>{
    if(page.screen==="experiments"){await experiments();return;}
    layout(state.experiment?"experiment":"runs");
    if(!state.experiment)window.showRunList();
    await loadRuns();
  };
  $("browse-experiments").onclick=()=>experiments().catch(failure);
  window.addEventListener("quorum:run-closed",()=>{if(screen==="experiment")renderExperiment().catch(failure);else window.showRunList();});
  window.addEventListener("quorum:comparing",()=>{if(screen==="experiment")renderExperiment().catch(failure);else crumb([node("span","All runs"),node("span","Comparison")]);});
  window.addEventListener("quorum:runs-loaded",()=>{if(screen==="experiment")renderExperiment().catch(failure);});
})();
