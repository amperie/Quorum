import "./event-detail.css";
import { renderSpaceDescription } from './space-description.js';

const node=(tag,text)=>{const element=document.createElement(tag);if(text!==undefined)element.textContent=text;return element;};
const text=value=>value==null?"Not recorded.":typeof value==='string'?value:JSON.stringify(value,null,2);
const fields=value=>value?.fields||{};
const payload=event=>fields(fields(event?.payload_json?.engine_event).payload);
// Remove codec envelopes for reading, retaining the unchanged record in Technical record.
export function readable(value) {
  if(Array.isArray(value))return value.map(readable);
  if(!value||typeof value!=='object')return value;
  if(value.type&&value.fields)return readable(value.fields);
  if(Object.keys(value).length===1&&Array.isArray(value.tuple))return value.tuple.map(readable);
  return Object.fromEntries(Object.entries(value).map(([key,item])=>[key,readable(item)]));
}

export function messageContent(data,event) {
  const selected=data.event||event,record=data.publication||selected,p=payload(record);
  if(data.information_flow?.after)return data.information_flow.after.payload;
  if(record.type==='core.space_projected')return fields(p.item).payload;
  if(['core.publish','core.space_write','core.space_source'].includes(record.type))return p.payload;
  return undefined;
}

export function evidenceBox(title,value) {
  const box=node('details'),body=node('div'),pre=node('pre'),status=node('span'),tools=node('div');
  box.className='event-evidence';body.className='evidence-content';tools.className='evidence-tools';
  box.append(node('summary',title),body);status.setAttribute('role','status');
  // Formatting large records is deferred until the user asks to see them.
  let formatted;
  const valueText=()=>formatted??=text(typeof value==='function'?value():value);
  const copy=node('button','Copy'),expand=node('button','Larger view');copy.type=expand.type='button';
  copy.onclick=async()=>{try{await navigator.clipboard.writeText(valueText());status.textContent='Copied.';}catch{status.textContent='Copy unavailable. Select the text to copy it.';}};
  const dialog=node('dialog'),close=node('button','Close larger view');close.type='button';dialog.className='evidence-dialog';
  dialog.setAttribute('aria-label',title);close.onclick=()=>dialog.close();
  dialog.oncancel=e=>e.stopPropagation();dialog.onkeydown=e=>e.stopPropagation();
  expand.onclick=()=>{dialog.replaceChildren(node('h3',title),close,node('pre',valueText()));dialog.showModal();};
  tools.append(copy,expand,status);body.append(tools,pre,dialog);
  box.ontoggle=()=>{if(box.open)pre.textContent=valueText();};
  return box;
}

function modelEvidence(models,parent) {
  if(!models?.length){parent.append(node('p','No model call was recorded with this event.'));return;}
  for(const [i,model] of models.entries()){
    const section=node('section');section.className='event-model';
    const status={success:'Completed',timeout:'Timed out',provider_error:'The model provider returned an error',schema_error:'The response did not match the required format',budget_exhausted:'The model budget was exhausted'}[model.call?.status]||model.call?.status||'Not recorded';
    section.append(node('h4',`Model call ${i+1}${model.call?.actor_id?` · ${model.call.actor_id}`:''}`),node('p',`Status: ${status}`),
      ...(model.system_prompt?[evidenceBox('Framework system prompt',model.system_prompt),evidenceBox('Conversation history',()=>readable(model.history))]:[]),
      evidenceBox('Model prompt',model.prompt),evidenceBox('Model response',model.response),
      evidenceBox('Structured model output',Object.keys(model.output||{}).length?model.output:undefined));parent.append(section);
    if(model.presentation?.title)section.insertBefore(node('p',model.presentation.title),section.children[2]);
  }
}

export function renderInteraction(data,event,{loadDecision}={}) {
  const root=node('section');root.className='event-detail';
  const selected=data.event||event,record=data.events?.find(e=>e.id===selected.id)||selected;
  const summary=selected.presentation||record.presentation||event.presentation||{};
  const content=data.publication?.presentation||summary,firstSection=content.sections?.length===1?content.sections[0]:null;
  const facts={...firstSection?.fields,...content.fields},flow=data.information_flow;
  const stage=event.information_stage||(selected.type==='core.delivered'?(payload(selected).delivered===true?'delivered':'issue'):selected.type==='core.space_projected'?(flow?.route_id?'routed':'published'):['core.space_source','core.space_write','core.publish'].includes(selected.type)?'published':['core.held','core.delivery_skipped'].includes(selected.type)?'issue':null);
  const space=flow?.after?.space_id||content.space,recipients=event.presentation?.participants||summary.participants||[];
  const titles={published:'Message published',routed:'Message moved between spaces',delivered:'Message delivered',issue:'Message delivery not completed'};
  root.append(node('h3',titles[stage]||summary.title||'Recorded event'));
  if(stage)root.append(node('p',stage==='delivered'?`Delivered${recipients.length?` to ${recipients.join(', ')}`:''}${space?` from ${space}`:''}.`:stage==='routed'?`${flow?.before?.space_id||'Source not recorded'} → ${space||'Destination not recorded'}.`:stage==='published'?`Published${space?` in ${space}`:''}. Delivery is recorded separately.`:'See the recorded reason below.'));
  for(const detail of content.space_details?.length?content.space_details:summary.space_details||[])root.append(renderSpaceDescription(detail));
  const description=facts['What happened']||summary.fields?.['What happened'];
  if(description||stage||!summary.title)root.append(node('h4',stage?(description?'What the message says':'Message summary'):'What happened'),node('p',description||(stage?'No message summary was recorded. Open Message contents to inspect this version of the payload.':content.title||'No plain-language description was recorded. Open the technical record for the available evidence.')));
  if(!description&&firstSection?.title)root.append(node('p',firstSection.title));
  const actor=data.command?.actor_id;
  if(actor)root.append(node('p',`${stage==='published'?'Action that triggered publication':stage?'Event handled by':'Acting agent'}: ${actor}.`));
  const hidden=new Set(['What happened','Space','Content type','Content','Delivery','Recipients','Transfer','Transformation','Round','Worker','Repair','Phase','Actions']);
  const useful=Object.entries(facts).filter(([key])=>!hidden.has(key));
  if(facts.Round!==undefined)root.append(node('p',`Task round ${facts.Round}`));
  if(useful.length){const list=node('dl');for(const [key,value] of useful.slice(0,6))list.append(node('dt',key),node('dd',String(value)));root.append(list);}
  if(typeof data.outcome?.accepted==='boolean')root.append(node('p',data.command?.kind==='core.decide'?'Decision recorded; proposed actions execute separately.':data.outcome.accepted?'Action accepted':`Action rejected: ${data.outcome.reason_code||'No reason recorded'}.`));
  const sections=node('details');sections.className='event-breakdown';sections.append(node('summary','More about this event'));
  const seen=new Set([description,...useful.slice(0,6).map(([key,value])=>`${key}: ${value}`)]);
  for(const part of [content,...(content.sections||[])]){
    const lines=[...Object.entries(part.fields||{}).filter(([key])=>!hidden.has(key)).map(([key,value])=>`${key}: ${value}`),...(part.items||[])].filter(line=>!seen.has(line));
    if(lines.length){if(part!==content)sections.append(node('h4',part.title));for(const line of lines){seen.add(line);sections.append(node('p',line));}}
  }
  if(sections.childElementCount>1)root.append(sections);
  const message=messageContent(data,event);
  if(stage||message!==undefined)root.append(evidenceBox('Message contents',message===undefined?undefined:()=>readable(message)));
  if(flow?.route_id){const transforms=node('details');transforms.className='event-versions';transforms.append(node('summary','Original and transformed versions'),node('p',`${flow.before?.space_id||'Unknown source'} → ${flow.after.space_id}`));
    for(const change of flow.route?.transforms||[])transforms.append(node('p',change.kind==='redact'?`Removed fields: ${change.fields.join(', ')}`:change.kind==='delay'?`Delivery delayed by ${change.delay_us} microseconds.`:'Contents passed through unchanged.'));
    transforms.append(node('p','Original content may not have been visible to the receiving agent.'),evidenceBox('Original published version',flow.original?()=>readable(flow.original.payload):undefined),evidenceBox('Before this transfer',flow.before?()=>readable(flow.before.payload):undefined),evidenceBox('Final version',()=>readable(flow.after.payload)));root.append(transforms);
  }
  const runtime=(data.related||data.events||[]).filter(e=>['core.tool_call','core.agent_turn'].includes(e.type));
  if(runtime.length)root.append(node('h3','Agent activity recorded in this decision'));
  for(const entry of runtime){const payload=fields(fields(entry.payload_json?.engine_event).payload);const section=node('section');section.className='event-runtime';
    section.append(node('h4',entry.type==='core.tool_call'?`Tool · ${payload.name}`:`Agent turn · ${payload.actor_id}`),node('p',`Status: ${payload.status}${payload.error?` · ${payload.error}`:''}`));
    for(const detail of entry.presentation?.space_details||[])section.append(renderSpaceDescription(detail));
    if(entry.type==='core.tool_call')section.append(evidenceBox('Tool arguments',payload.arguments_json),evidenceBox('Tool result',payload.output_json));
    else section.append(node('p',`${payload.model_calls} model calls · ${payload.tool_calls} tool calls · ${payload.action_count} final actions`));
    root.append(section);
  }
  modelEvidence(data.models,root);
  if(data.previous_decision&&loadDecision){const earlier=node('details');earlier.className='earlier-models';earlier.append(node('summary','Model calls in the previous decision'),node('p','This is the preceding recorded decision; it is not proof that it caused this event.'));let loading=false,status;
    earlier.ontoggle=async()=>{if(!earlier.open||loading)return;loading=true;status?.remove();status=node('p','Loading model calls…');earlier.append(status);try{const previous=await loadDecision(data.previous_decision);status.remove();modelEvidence(previous.models,earlier);}catch{status.textContent='Could not load model calls. Close and reopen to retry.';loading=false;}};root.append(earlier);}
  root.append(evidenceBox('Technical record',{event:selected,publication:data.publication,command:data.command,outcome:data.outcome,models:data.models,information_flow:flow,transition:data.raw_commit}));
  return root;
}
