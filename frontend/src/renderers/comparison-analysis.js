// Indexed evidence stays usable without expanding either run's archive.
import { decisionAxis } from "../decision-axis";
export async function mountComparisonAnalysis(root, runs, view, current, q) {
  const {node, api, query} = q;
  const lanes=node("div",undefined,"inspection-lanes");root.append(lanes);
  await Promise.all(runs.map(async (run,index)=>{
    const axis=decisionAxis(run.decision_axis,run.horizon);
    const lane=node("section",undefined,"inspection-lane");lanes.append(lane);
    lane.append(node("h3",`${index?"Treatment":"Baseline"} · ${run.name}`));
    const open=node("button","Open run details");open.onclick=()=>q.openRun(run.id);lane.append(open);
    if(!run.analysis_coverage){lane.append(node("p","Open this run to inspect its full recorded history."));return;}
    const kind=node("select"),label=node("label","Recorded evidence"),list=node("div"),detail=node("div"),more=node("button","Next page");
    kind.setAttribute("aria-label",`Recorded evidence · ${run.id}`);
    for(const [key,title] of [["event","Events"],["model_call","Model calls"],["communication","Communications"],["state_fact","State summaries"]])kind.append(new Option(title,key));
    label.append(kind);lane.append(label,list,more,detail);
    let cursor=null,generation=0;
    async function load(next=false){
      const request=++generation;more.disabled=true;list.replaceChildren(node("p","Loading recorded evidence…"));detail.replaceChildren();
      try{
        const result=await api(`/runs/${run.id}/critical-analysis?${query({view,kind:kind.value,limit:50,cursor:next?cursor:null})}`);
        if(!current()||request!==generation)return;
        cursor=result.page.next_cursor;list.replaceChildren();
        if(!result.data.length)list.append(node("p","No records in this section."));
        for(const row of result.data){
          const payload=row.payload,item=node("details"),summary=node("summary",`${axis.label(row.time_us,q.seconds)} · ${payload.presentation?.title||payload.type||row.kind}${row.actor_id?" · "+row.actor_id:""}`);
          item.append(summary);list.append(item);
          item.ontoggle=async()=>{
            if(!item.open||item.dataset.loaded)return;item.dataset.loaded="true";
            try{
              const exact=payload.content_key?(await api(`/runs/${run.id}/critical-content/${payload.content_key}?${query({view})}`)).data:payload;
              if(current()&&request===generation)item.append(q.evidenceDetails("Recorded details",exact));
            }catch(error){delete item.dataset.loaded;if(current())item.append(node("p",error.message,"missing"));}
          };
        }
        more.hidden=!cursor;more.disabled=false;
      }catch(error){if(current()&&request===generation)list.replaceChildren(node("p",error.message,"missing"));}
    }
    kind.onchange=()=>load();more.onclick=()=>load(true);await load();
  }));
}
