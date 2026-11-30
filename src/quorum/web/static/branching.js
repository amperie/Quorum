"use strict";
(() => {
  const {state,$,node,api,post,failure}=window.quorum;
  const button=(text,action)=>{const b=node("button",text);b.type="button";b.onclick=()=>Promise.resolve().then(action).catch(failure);return b;};
  const field=(root,title,type="text",value="")=>{const label=node("label",title),input=node("input");input.type=type;input.value=value;input.setAttribute("aria-label",title);label.append(input);root.append(label);return input;};
  const select=(root,title,values)=>{const label=node("label",title),input=node("select");input.setAttribute("aria-label",title);for(const value of values){const option=node("option",value);option.value=value;input.append(option);}label.append(input);root.append(label);return input;};
  const original=window.mountRunDetail;
  window.mountRunDetail=async(...args)=>{
    await original(...args);
    const [run,,epoch]=args;if(epoch!==state.detailEpoch)return;
    document.querySelector("#branch-controls")?.remove();
    const root=node("details");root.id="branch-controls";root.append(node("summary","Branch this run"));$("run-tabs").before(root);
    let loaded=false;
    root.addEventListener("toggle",async()=>{
      if(!root.open||loaded)return;loaded=true;
      try{const options=(await api(`/runs/${run.id}/branch-options`)).data;if(epoch!==state.detailEpoch)return;
        if(!options.supported){root.append(node("p","This run does not support checkpoints."));return;}
        root.append(node("p","Create independent continuations before a round begins. All branches keep the original end time and inherit prior model usage. Shared history is preserved through ancestry."));
        for(const edge of options.lineage){root.append(button("Open parent run",()=>window.quorum.openRun(edge.parent_run_id)));}
        const controls=node("div",undefined,"activity-controls");root.append(controls);
        const round=field(controls,"Fork before round (zero-based)","number","1");round.min=options.min_round;round.max=options.max_round;round.value=String(Math.max(options.min_round,Math.min(1,options.max_round)));
        const seed=field(controls,"Continuation seeds (comma-separated)","text",String(options.seed));
        const seeds=()=>{const parts=seed.value.split(",").map(s=>s.trim()),values=parts.map(Number);if(parts.some(s=>!s)||values.some(v=>!Number.isSafeInteger(v)||v<0)||new Set(values).size!==values.length)throw new Error("Enter distinct nonnegative integer seeds.");return values;};
        const rows=node("div"),alternatives=[];root.append(rows);
        function add(name,baseline=false){
          const row=node("fieldset"),heading=node("legend",baseline?"Baseline":"Alternative");row.append(heading);rows.append(row);
          const nameInput=field(row,"Branch name","text",name);
          const kind=select(row,"Change",baseline?["None"]:[...(options.spaces.length?["Information"]:[]),...(Object.keys(options.actions).length?["Decision"]:[]),"None"]),details=node("div");row.append(details);
          let target,action,text,inputs=[];
          function render(){details.replaceChildren();inputs=[];target=action=text=null;
            if(kind.value==="Information"){target=select(details,"Information space",options.spaces);text=field(details,"Information text");}
            if(kind.value==="Decision"){
              target=select(details,"Actor",options.actors);action=select(details,"Action",Object.keys(options.actions));const payload=node("div");details.append(payload);
              const renderFields=()=>{payload.replaceChildren();inputs=[];const schema=options.actions[action.value];
                for(const [key,definition] of Object.entries(schema?.properties||{})){
                  const input=definition.enum?select(payload,key,definition.enum):definition.type==="boolean"?select(payload,key,["false","true"]):field(payload,key,definition.type==="integer"||definition.type==="number"?"number":"text",definition.default??"");
                  if(definition.type==="boolean")input.value=String(definition.default??false);
                  if(definition.$ref||definition.type==="object"||definition.type==="array")input.placeholder="JSON";
                  inputs.push([key,input,definition,schema.required?.includes(key)]);
                }};action.onchange=renderFields;renderFields();
            }}
          kind.onchange=render;render();
          const item={row,read:()=>{const interventions=[];
            if(kind.value==="Information")interventions.push({kind:"information",round_index:Number(round.value),target:target.value,text:text.value});
            if(kind.value==="Decision"){const payload={};for(const [key,input,definition,required] of inputs){if(input.value===""&&!required)continue;if(input.value===""&&required)throw new Error(`Enter ${key}.`);payload[key]=definition.type==="integer"||definition.type==="number"?Number(input.value):definition.type==="boolean"||definition.$ref||definition.type==="object"||definition.type==="array"?JSON.parse(input.value):input.value;}
              interventions.push({kind:"decision",round_index:Number(round.value),target:target.value,action:action.value,payload});}
            return {name:nameInput.value,seed:seeds()[0],interventions};}};
          alternatives.push(item);if(!baseline)row.append(button("Remove alternative",()=>{alternatives.splice(alternatives.indexOf(item),1);row.remove();updateBudget();}));updateBudget();
        }
        const budgets=node("div",undefined,"activity-controls"),calls=field(budgets,"Maximum new model calls","number","0"),tokens=field(budgets,"Maximum new model tokens","number","0");
        function updateBudget(){calls.value=String(options.max_calls_per_branch*alternatives.length*seeds().length);tokens.value=String(options.max_tokens_per_branch*alternatives.length*seeds().length);}
        seed.onchange=()=>{try{updateBudget();}catch(error){failure(error);}};add("Baseline",true);add("Alternative A");root.append(button("Add alternative",()=>{if(alternatives.length<options.max_children)add(`Alternative ${alternatives.length}`);}),budgets);
        const live=field(root,"Allow live model calls (may incur provider charges)","checkbox");live.checked=false;live.parentElement.hidden=!options.live;
        const preview=node("pre"),status=node("div");root.append(preview,status);
        let prepared=null,key=null;
        const request=()=>{const branches=seeds().flatMap(seed=>alternatives.map(a=>({...a.read(),seed})));if(branches.length>options.max_children)throw new Error(`Select at most ${options.max_children} continuations, including all seeds.`);return {parent_run_id:run.id,round_index:Number(round.value),branches,max_calls:Number(calls.value),max_tokens:Number(tokens.value),allow_live:live.checked};};
        const launch=button("Launch reviewed branches",async()=>{
          if(JSON.stringify(request())!==prepared)throw new Error("Review the current branch settings before launching.");
          launch.disabled=true;
          try{const response=await post("/branches",{...request(),key});await poll(response.data);}
          catch(error){launch.disabled=false;throw error;}
        });launch.disabled=true;
        root.append(button("Review branches",()=>{prepared=JSON.stringify(request());key=crypto.randomUUID();preview.textContent=`Seeds: ${seeds().join(", ")}\n`+alternatives.map(a=>{const b=a.read();return `${b.name}: ${b.interventions.length?b.interventions.map(i=>i.kind==="information"?`publish to ${i.target}: ${i.text}`:`override ${i.target} with ${i.action} ${JSON.stringify(i.payload)}`).join("; "):"unchanged baseline"}`;}).join("\n");launch.disabled=false;}),launch);
        async function poll(job){if(epoch!==state.detailEpoch)return;status.replaceChildren(node("p",job.done?"Branch job finished":"Branches are running. Cancellation takes effect between committed steps."));
          for(const child of job.runs){const line=node("p",`${child.name}: ${child.status} `);if(["queued","running"].includes(child.status))line.append(button("Cancel",()=>post(`/branches/${job.key}/cancel/${child.run_id}`,{})));else line.append(button("Open",()=>window.quorum.openRun(child.run_id)));status.append(line);}
          if(job.done){status.append(button("Compare branches",()=>window.compareBranchRuns(job.runs.map(r=>r.run_id))));return;}
          setTimeout(()=>api(`/branches/${job.key}`).then(r=>poll(r.data)).catch(failure),1000);
        }
      }catch(error){loaded=false;failure(error);}
    });
  };
  window.compareBranchRuns=async ids=>{
    const epoch=++state.detailEpoch;window.quorum.savePage({run:null,comparison:ids});$("detail").hidden=true;
    const view=(await post("/read-views",{run_ids:ids})).data;
    const pairs=await Promise.all(ids.slice(1).map(id=>post("/comparisons/diff",{baseline_id:ids[0],treatment_id:id,view})));
    if(epoch!==state.detailEpoch)return;state.view=view;
    const runs=[pairs[0].data.baseline,...pairs.map(p=>p.data.treatment)],box=$("comparison");
    const lineage=[pairs[0].data.interventions[0],...pairs.map(p=>p.data.interventions[1])];
    runs.forEach((r,i)=>r.fork_time_us=lineage[i]?.fork_time_us);
    box.replaceChildren(node("h2","Compare branches"),node("p",`Baseline: ${runs[0].name}. Shared history is inherited; differences are descriptive, not proof of causation.`));box.hidden=false;
    const baseline=select(box,"Baseline run",runs.map(r=>`${r.name} · seed ${r.continuation_seed}`));baseline.onchange=()=>{const chosen=runs[baseline.selectedIndex].id;window.compareBranchRuns([chosen,...ids.filter(id=>id!==chosen)]).catch(failure);};
    if(lineage.every(Boolean)){
      const summary=node("section"),metric=select(summary,"Paired outcome",pairs[0].data.metrics.filter(m=>typeof m.baseline?.value_json==="number").map(m=>m.metric_key)),output=node("div");
      summary.append(button("Summarize matched continuations",async()=>{
        const result=(await post("/branch-summary",{run_ids:ids,baseline_name:runs[0].name,metric_key:metric.value})).data;
        output.replaceChildren(node("p",result.interpretation));
        for(const arm of result.arms)output.append(node("p",`${arm.name}: mean difference ${arm.mean_difference}; ${arm.continuation_pairs} matched futures from ${arm.checkpoint_count} checkpoints.`),window.quorum.evidenceDetails("Variation within each checkpoint",arm.within_checkpoint));
        output.append(window.quorum.evidenceDetails("Excluded pairs",result.exclusions));
      }),output);box.append(summary);
    }
    const jumps=[];
    for(const pair of pairs){const data=pair.data,section=node("section");section.append(node("h3",data.treatment.name));
      section.append(window.quorum.evidenceDetails("Interventions and fork",data.interventions));
      if(data.warnings.length)section.append(node("p",data.warnings.join(" · "),"missing"));
      for(const m of data.metrics)if(m.difference!=null)section.append(node("p",`${m.metric_key}: ${m.difference>=0?"+":""}${m.difference} from baseline`));
      for(const [key,title] of [["first_observation_difference","First observation difference"],["first_action_difference","First action difference"],["first_state_difference","First recorded state difference"],["first_metric_difference","First measurement difference"]]){
        section.append(window.quorum.evidenceDetails(title,data[key]||"No difference found in recorded evidence"));
        if(data[key])jumps.push([section,title,data[key].sim_time_us]);}
      box.append(section);
    }
    const charts=node("div");box.append(charts);const jump=await window.mountComparisonInspection(charts,runs,view,epoch);
    if(epoch===state.detailEpoch)for(const [section,title,time] of jumps)section.append(button(`Inspect: ${title.toLowerCase()}`,()=>jump(time)));
  };
})();
