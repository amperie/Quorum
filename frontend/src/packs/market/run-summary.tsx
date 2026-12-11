import { useEffect, useRef, useState } from "react";
import { api, query } from "../../runtime";
import { Status, useResource } from "../../components";
import { ModelCallDetails } from "../../critical-timeline";
import { decisionAxis } from "../../decision-axis";
import type { RecordData, Run } from "../../types";
import "./run-summary.css";
import { RecordedMetric, SummaryChart } from "./summary-charts";
import { decisionText, recordedDecision } from "./decision-summary";

const colors=["#2459a6","#a13d32","#20817c","#7750aa","#9a650d","#ad3372","#38692c","#4d6084","#b45309","#5650ca"];
const number=(value:unknown)=>value==null?"Unavailable":Number(value).toLocaleString(undefined,{maximumFractionDigits:2});
const count=(value:unknown)=>value==null?"?":Number(value).toLocaleString(undefined,{notation:"compact",maximumFractionDigits:1});
export const money=(value:unknown,instrument:RecordData)=>value==null?"Unavailable":`${number(Number(value)/(instrument?.display_divisor||100))} ${instrument?.currency||""}`.trim();
const raw=(value:unknown)=><details><summary>Complete recorded data</summary><pre>{JSON.stringify(value,null,2)}</pre></details>;

function RecordedCall({call,run,view}:{call:RecordData;run:Run;view:RecordData}) {
  const result=useResource(signal=>api(`/runs/${run.id}/critical-content/${call.content_key}?${query({view})}`,{signal}),[run.id,view,call.content_key]);
  return <Status {...result}>{result.data&&<><ModelCallDetails content={result.data.data}/>{raw(result.data.data)}</>}</Status>;
}
function Decision({decision,run,view,instruments}:{decision:RecordData;run:Run;view:RecordData;instruments:RecordData}) {
  const [opened,setOpened]=useState<Record<string,boolean>>({});
  return <section className="summary-decision"><h3>{decision.actor_id} · Decision {Number(decision.decision_index)+1}</h3>
    {decision.actions===null?<p>Submitted actions were not retained in this legacy summary.</p>:!decision.actions?.length?<p>No action submitted.</p>:<ul>{decision.actions.map((a:RecordData,i:number)=><li key={i}>
      {a.side||a.command_kind} {a.quantity!=null?`${a.quantity} shares`:""} {a.symbol||""}{a.price!=null?` at ${money(a.price,instruments[a.symbol]||{currency:"minor units",display_divisor:1})}`:""}{a.order_id?` · Order ${a.order_id}`:""}
    </li>)}</ul>}
    {!decision.model_calls.length&&<p>No model call recorded for this decision.</p>}
    {decision.model_calls.map((call:RecordData,i:number)=><details key={call.id||i} onToggle={e=>{const open=e.currentTarget.open;setOpened(old=>({...old,[i]:open}));}}>
      <summary>{call.provider} / {call.model_version||"Model"} · {call.purpose} · attempt {call.attempt} · {call.status}</summary>
      {opened[i]&&(call.content_key?<RecordedCall call={call} run={run} view={view}/>:<p>Prompt content was not retained.</p>)}
    </details>)}
  </section>;
}
function Details({selected,data,run,view,close}:{selected:RecordData;data:RecordData;run:Run;view:RecordData;close:()=>void}) {
  const dialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const previous=document.activeElement as HTMLElement;dialog.current?.showModal();return()=>previous?.focus();},[]);
  const trade=selected.trade_id?selected:null;
  const linked=(id:string)=>data.decisions.find((d:RecordData)=>d.id===id);
  const decisions=trade?[trade.buy_decision,trade.sell_decision].filter((id,i,ids)=>id&&ids.indexOf(id)===i).map(linked).filter(Boolean):[selected];
  return <dialog ref={dialog} className="evidence-dialog market-trade-dialog" aria-label={trade?"Trade details":"Decision details"} onCancel={close}>
    <button onClick={close}>Close details</button><h2>{trade?`${trade.symbol} · ${trade.quantity} shares`:"Agent decision"}</h2>
    {trade&&<><p><strong>{trade.seller}</strong> sold to <strong>{trade.buyer}</strong> at {trade.price_label||money(trade.price,data.instruments[trade.symbol])} per share.</p>
      <dl className="summary-facts"><div><dt>Buyer holdings</dt><dd>{number(trade.buyer_before)} → {number(trade.buyer_after)}</dd></div>
        <div><dt>Seller holdings</dt><dd>{number(trade.seller_before)} → {number(trade.seller_after)}</dd></div>
        <div><dt>Trade value, before fees</dt><dd>{trade.price==null?"Unavailable":money(trade.price*trade.quantity,data.instruments[trade.symbol])}</dd></div>
        <div><dt>Buyer / seller fees</dt><dd>{money(trade.buyer_fee,data.instruments[trade.symbol])} / {money(trade.seller_fee,data.instruments[trade.symbol])}</dd></div></dl>
      <h3>Decisions linked to the executed orders</h3>
      {(!linked(trade.buy_decision)||!linked(trade.sell_decision))&&<p>Some exact decision links were not retained in this run. No nearby prompt has been substituted.</p>}
    </>}
    {decisions.map((d:RecordData)=><div key={d.id}><p className="decision-result">{decisionText(d,data.instruments,data.transfers)}</p><Decision decision={d} run={run} view={view} instruments={data.instruments}/></div>)}
    {raw(selected)}
  </dialog>;
}

function GroupDetails({items,label,describe,choose,close}:{items:RecordData[];label:(time:string|number)=>string;describe:(item:RecordData)=>string;choose:(item:RecordData)=>void;close:()=>void}) {
  const ref=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const previous=document.activeElement as HTMLElement;ref.current?.showModal();return()=>previous?.focus();},[]);
  return <dialog ref={ref} className="evidence-dialog market-trade-dialog" aria-label="Grouped activity" onCancel={close}><button onClick={close}>Close group</button><h2>Activity at nearby times</h2>
    <p>Choose an individual recorded event. The chart groups close markers without changing their execution times.</p>
    {items.map((item,i)=><div className="summary-activity-row" key={i}><button onClick={()=>choose(item)}>{label(item.time_us)} · {item.trade_id?`${item.seller} → ${item.buyer} · ${item.quantity} shares`:`${item.actor_id} · Decision ${Number(item.decision_index)+1}`}</button>{!item.trade_id&&<span className="decision-result">{describe(item)}</span>}</div>)}
  </dialog>;
}

export function MarketRunSummary({run,view,data,descriptors}:{run:Run;view:RecordData;data:RecordData;descriptors:RecordData}) {
  const axis=decisionAxis(descriptors.decision_axis,run.horizon);
  const [symbol,setSymbol]=useState<string>(data.symbols[0]||""),[hidden,setHidden]=useState<string[]>([]);
  const [selected,setSelected]=useState<RecordData|null>(null);
  const [showTransfers,setShowTransfers]=useState(false);
  const [hoveredTrades,setHoveredTrades]=useState<string[]|null>(null),[focusedTrades,setFocusedTrades]=useState<string[]|null>(null);
  const activeTrades=new Set(hoveredTrades||focusedTrades||[]);
  const highlighted=(items:RecordData[])=>items.some(t=>activeTrades.has(t.trade_id));
  const transferClass=(items:RecordData[])=>`transfer-edge${highlighted(items)?" is-active":showTransfers?" is-muted":" is-hidden"}`;
  const highlightEvents=(items:RecordData[])=>({
    onMouseEnter:()=>{setDecisionHover(null);setHoveredTrades(items.map(t=>t.trade_id));},onMouseLeave:()=>setHoveredTrades(null),
    onFocus:()=>{setDecisionHover(null);setFocusedTrades(items.map(t=>t.trade_id));},onBlur:()=>setFocusedTrades(null),
  });
  const [range,setRange]=useState<[number,number]>([axis.enabled?1:0,axis.count||Number(run.horizon)/1e6]);
  useEffect(()=>{setHoveredTrades(null);setFocusedTrades(null);},[symbol,hidden,range]);
  const [cursor,setCursor]=useState<number|null>(null);
  const cursorRoot=useRef<HTMLDivElement>(null),frame=useRef(0);
  useEffect(()=>()=>cancelAnimationFrame(frame.current),[]);
  const moveCursor=(value:number)=>{cancelAnimationFrame(frame.current);frame.current=requestAnimationFrame(()=>{
    cursorRoot.current?.querySelectorAll(".summary-cursor").forEach(line=>{line.setAttribute("x1",String(value));line.setAttribute("x2",String(value));line.setAttribute("visibility","visible");});
  });};
  const [focusRound,setFocusRound]=useState<number|null>(null);
  const [cluster,setCluster]=useState<RecordData[]|null>(null);
  const [decisionOverrides,setDecisionOverrides]=useState<Record<string,RecordData>>({});
  const [decisionHover,setDecisionHover]=useState<RecordData[]|null>(null);
  const batches=useRef(new Map<string,Promise<RecordData>>()),alive=useRef(true);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
  const loadDecisions=async (items:RecordData[])=>{
    // Hover/group previews are bounded and reuse each shared decision batch.
    const pending=items.filter(d=>d.actions==null&&d.batch_content_key&&!decisionOverrides[d.id]).slice(0,20);
    for(let offset=0;offset<pending.length&&alive.current;offset+=3)await Promise.all(pending.slice(offset,offset+3).map(async d=>{
      try{
        const key=d.batch_content_key;
        if(!batches.current.has(key)){
          batches.current.set(key,api(`/runs/${run.id}/critical-content/${key}?${query({view})}`).then(r=>r.data));
          if(batches.current.size>128)batches.current.delete(batches.current.keys().next().value!);
        }
        const resolved=recordedDecision(d,await batches.current.get(key)!);
        if(alive.current)setDecisionOverrides(old=>({...old,[d.id]:resolved}));
      }catch{if(alive.current)setDecisionOverrides(old=>({...old,[d.id]:{...d,summary_error:true}}));}
    }));
  };
  const executions=new Map<string,RecordData[]>();
  for(const trade of data.transfers)for(const id of new Set([trade.buy_decision,trade.sell_decision].filter(Boolean))){const rows=executions.get(id as string)||[];rows.push(trade);executions.set(id as string,rows);}
  const describeDecision=(d:RecordData)=>decisionText(decisionOverrides[d.id]||d,data.instruments,executions.get(d.id)||[]);
  const metrics:RecordData[]=[...(descriptors.series||[])].sort((a,b)=>a.label.localeCompare(b.label));
  const [metric,setMetric]=useState<string>(metrics.find(d=>d.key==="market.allocative_efficiency_percent")?.key||descriptors.featured_series?.find((key:string)=>metrics.some(d=>d.key===key))||metrics[0]?.key||"");
  const position=(time:string|number)=>Number(axis.position(time))/1e6;
  const start=range[0],end=axis.enabled?range[1]+1:range[1],span=Math.max(1,end-start);
  const low=String(axis.enabled?axis.boundary(start):Math.round(start*1e6)),high=String(axis.enabled?axis.boundary(range[1],true):Math.round(range[1]*1e6));
  const x=(time:string|number)=>180+((position(time)-start)/span)*880;
  const inRange=(time:string|number)=>BigInt(time)>=BigInt(low)&&BigInt(time)<=BigInt(high);
  const allTrades:RecordData[]=data.transfers.filter((t:RecordData)=>t.symbol===symbol);
  const trades=allTrades.filter(t=>inRange(t.time_us));
  const agents:string[]=data.agents.filter((a:string)=>!hidden.includes(a));
  const decisions:RecordData[]=data.decisions.filter((d:RecordData)=>agents.includes(d.actor_id)&&inRange(d.time_us));
  const color=(actor:string)=>colors[data.agents.indexOf(actor)%colors.length];
  const y=(actor:string)=>55+agents.indexOf(actor)*94;
  const label=(time:string|number)=>axis.enabled?axis.label(time,()=>""):`${number(Number(time)/1e6)} seconds`;
  const ticks=Array.from(new Set(Array.from({length:Math.min(6,Math.ceil(span)+1)},(_,i)=>axis.enabled?Math.round(start+i*(range[1]-start)/(Math.min(6,Math.ceil(span)+1)-1)):start+i*span/(Math.min(6,Math.ceil(span)+1)-1))));
  const choosePoint=(time:string|number)=>{setCursor(x(time));setFocusRound(Math.min(range[1],Math.max(start,Math.floor(position(time)))));};
  const chartProps={x,cursor,setCursor:moveCursor,choose:choosePoint,label};
  const volumes=new Map<number,{time_us:number;value:number}>();
  if(axis.enabled&&range[1]-start<500)for(let round=start;round<=range[1];round++)volumes.set(round,{time_us:Number(axis.boundary(round)),value:0});
  for(const trade of trades){const bucket=axis.enabled?Number(axis.input(trade.time_us)):Number(trade.time_us);const point=volumes.get(bucket)||{time_us:axis.enabled?Number(axis.boundary(bucket)):Number(trade.time_us),value:0};point.value+=trade.quantity;volumes.set(bucket,point);}
  // Cluster nearby executions rather than inventing distinct times or overpainting holdings.
  const clusters:RecordData[][]=[];
  for(const trade of trades){const last=clusters.at(-1);if(last&&Math.abs(x(trade.time_us)-x(last[0].time_us))<64)last.push(trade);else clusters.push([trade]);}
  const singles=clusters.filter(group=>group.length===1).map(group=>group[0]);
  const connections=clusters.filter(group=>group.length>1).flatMap((group,index)=>{
    const pairs=new Map<string,RecordData[]>();
    for(const trade of group){
      if(!agents.includes(trade.seller)||!agents.includes(trade.buyer))continue;
      const key=JSON.stringify([trade.seller,trade.buyer]);
      const items=pairs.get(key);
      if(items)items.push(trade);else pairs.set(key,[trade]);
    }
    return [...pairs.entries()].map(([key,items],i)=>({key:`${index}:${key}`,items,
      seller:items[0].seller,buyer:items[0].buyer,quantity:items.reduce((sum,t)=>sum+t.quantity,0),
      anchor:x(group[0].time_us)+19,bend:x(group[0].time_us)+39+(i%4)*4}));
  });
  const decisionGroups:RecordData[][]=[];
  for(const actor of agents){let group:RecordData[]=[];for(const d of decisions.filter(d=>d.actor_id===actor)){
    if(group.length&&x(d.time_us)-x(group[0].time_us)>=22){decisionGroups.push(group);group=[];}group.push(d);
  }if(group.length)decisionGroups.push(group);}
  const crowded=clusters.length*agents.length+decisionGroups.length+connections.length>2000;
  return <section className="market-summary" aria-label="Market run summary">
    <h2>Trading summary</h2>
    <div className="summary-controls"><label>Symbol<select value={symbol} onChange={e=>setSymbol(e.target.value)}>{data.symbols.map((s:string)=><option key={s}>{s}</option>)}</select></label>
      <label>From {axis.enabled?"round":"seconds"}<input type="number" min={axis.enabled?1:0} max={range[1]} value={range[0]} onChange={e=>{const v=Number(e.target.value);if((!axis.enabled||Number.isInteger(v))&&v>=(axis.enabled?1:0)&&v<=range[1]){setRange([v,range[1]]);setCursor(null);}}}/></label>
      <label>Through {axis.enabled?"round":"seconds"}<input type="number" min={range[0]} max={axis.count||Number(run.horizon)/1e6} value={range[1]} onChange={e=>{const v=Number(e.target.value);if((!axis.enabled||Number.isInteger(v))&&v>=range[0]&&v<=(axis.count||Number(run.horizon)/1e6)){setRange([range[0],v]);setCursor(null);}}}/></label>
      <button onClick={()=>setRange([axis.enabled?1:0,axis.count||Number(run.horizon)/1e6])}>Full run</button>
      <button aria-pressed={showTransfers} onClick={()=>setShowTransfers(value=>!value)}>Show transfer lines</button></div>
    <label className="summary-metric-choice">Metric above trading timeline<select value={metric} onChange={e=>setMetric(e.target.value)}>{metrics.map(d=><option key={d.key} value={d.key}>{d.label}</option>)}</select></label>
    {focusRound!=null&&<p>Selected {axis.enabled?"round":"second"}: {focusRound} <button onClick={()=>{setRange([focusRound,focusRound]);setFocusRound(null);setCursor(null);setCluster(null);}}>Focus timeline here</button> <button onClick={()=>{setFocusRound(null);setCursor(null);}}>Clear selection</button></p>}
    <details className="summary-agents"><summary>Agents · {agents.length} of {data.agents.length} shown</summary>
      <button onClick={()=>setHidden([])}>Show all agents</button>{data.agents.map((a:string)=><label key={a}><input type="checkbox" checked={!hidden.includes(a)} onChange={()=>setHidden(old=>old.includes(a)?old.filter(v=>v!==a):[...old,a])}/><span style={{color:color(a)}}>●</span> {a}</label>)}
    </details>
    <p className="summary-key">○ Holdings after trade · ━ Holding interval · ↓ Executed transfer · ◆ Agent decision</p>
    <p className="summary-key">Hover or keyboard-focus a trade marker to reveal its incoming and outgoing transfers. Connections are shown between visible agents.</p>
    <p>{data.note}</p>
    <p className="summary-scroll-hint">Scroll the charts horizontally to follow later rounds. All charts and lanes scroll together.</p>
    <div ref={cursorRoot} className="summary-scroll" role="region" aria-label="Agent ownership swimlanes" tabIndex={0}><div className="summary-aligned">
      <RecordedMetric {...chartProps} title={`${symbol} price`} run={run} view={view} metricKey={`market.price:${symbol}`} start={low} end={high}/>
      {volumes.size<=500?<SummaryChart {...chartProps} title={`${symbol} executed volume${axis.enabled?" per round":" per timestamp"}`} units="shares" points={[...volumes.values()]} bars/>:<p>Narrow the range to show executed volume at up to 500 recorded rounds or timestamps.</p>}
      {metric&&<RecordedMetric {...chartProps} title={metrics.find(d=>d.key===metric)?.label||metric} run={run} view={view} metricKey={metric} start={low} end={high}/>}
      <h3>Agent holdings and decisions · {symbol}</h3>
      {decisionHover&&<aside className="decision-preview" role="status"><strong>Recorded decisions</strong>{decisionHover.slice(0,20).map(d=><div key={d.id}>{label(d.time_us)} · {d.actor_id}: {describeDecision(d)}</div>)}{decisionHover.length>20&&<p>First 20 decisions shown. Open an individual decision for details.</p>}</aside>}
      {crowded?<p role="status">This range contains {trades.length} trades and {decisions.length} decisions. Narrow the range to show up to 2,000 grouped lane markers.</p>:<svg viewBox={`0 0 1100 ${agents.length*94+60}`} aria-label={`${symbol} holdings and transfers`} onMouseMove={e=>{const box=e.currentTarget.getBoundingClientRect();moveCursor(Math.max(180,Math.min(1060,(e.clientX-box.left)/box.width*1100)));}}>
        <defs>{agents.map(a=><marker key={a} id={`transfer-${data.agents.indexOf(a)}`} markerUnits="userSpaceOnUse" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8" fill={color(a)}/></marker>)}</defs>
        {ticks.map((tick,i)=><g key={i}><line x1={180+(tick-start)/span*880} x2={180+(tick-start)/span*880} y1="20" y2={agents.length*94+10} stroke="#e1e7f0"/><text x={180+(tick-start)/span*880} y="15" textAnchor="middle">{axis.enabled?`Round ${number(tick)}`:`${number(tick)} s`}</text></g>)}
        {agents.map(a=>{
          let holdings=data.holdings_available?data.initial[symbol]?.[a]:null,last=180;
          const segments:RecordData[]=[];
          for(const t of allTrades){if(t.buyer!==a&&t.seller!==a)continue;if(BigInt(t.time_us)<BigInt(low)){holdings=t.buyer===a?t.buyer_after:t.seller_after;continue;}if(BigInt(t.time_us)>BigInt(high))break;
            segments.push({from:last,to:x(t.time_us),holdings});last=x(t.time_us);holdings=t.buyer===a?t.buyer_after:t.seller_after;
          }
          segments.push({from:last,to:1060,holdings});
          const intervals:RecordData[]=[];
          for(const segment of segments.filter(s=>s.holdings>0)){
            const previous=intervals.at(-1);
            if(previous&&previous.to===segment.from){previous.to=segment.to;if(previous.holdings!==segment.holdings)previous.holdings=null;}
            else intervals.push({...segment});
          }
          return <g key={a}><text x="8" y={y(a)+4} fill={color(a)} fontWeight="700">{a}</text><line x1="180" x2="1060" y1={y(a)} y2={y(a)} stroke="#dde4ed"/>
            {intervals.map((s,i)=><line key={i} x1={s.from} x2={s.to} y1={y(a)} y2={y(a)} stroke={color(a)} strokeWidth="5"><title>{a}: {s.holdings==null?"positive holdings; inspect executions for quantities":`${s.holdings} shares held`}</title></line>)}
            <text x="145" y={y(a)+4} textAnchor="end">{data.holdings_available?number(segments[0]?.holdings):"?"}</text>
          </g>;
        })}
        {singles.filter(t=>agents.includes(t.buyer)&&agents.includes(t.seller)).map(t=><g key={t.trade_id} className={transferClass([t])} {...highlightEvents([t])} role="button" tabIndex={showTransfers||highlighted([t])?0:-1} aria-label={`${label(t.time_us)}: ${t.seller} sells ${t.quantity} ${symbol} to ${t.buyer}`} onClick={()=>setSelected(t)} onKeyDown={e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();setSelected(t);}}}>
          <title>{label(t.time_us)} · {t.seller} → {t.buyer}: {t.quantity} shares. Click for details.</title>
          <line className="transfer-link" x1={x(t.time_us)} x2={x(t.time_us)} y1={y(t.seller)} y2={y(t.buyer)+(y(t.buyer)>y(t.seller)?-15:15)} stroke={color(t.seller)} strokeWidth="2" markerEnd={`url(#transfer-${data.agents.indexOf(t.seller)})`}/>
          <line x1={x(t.time_us)} x2={x(t.time_us)} y1={y(t.seller)} y2={y(t.buyer)} stroke="transparent" strokeWidth="14"/>
          <text className="transfer-quantity" x={x(t.time_us)+5} y={(y(t.seller)+y(t.buyer))/2}>−{t.quantity} / +{t.quantity}</text>
        </g>)}
        {connections.map(c=>{
          const path=`M${c.anchor},${y(c.seller)} C${c.bend},${y(c.seller)} ${c.bend},${y(c.buyer)} ${c.anchor},${y(c.buyer)}`;
          const choose=()=>c.items.length===1?setSelected(c.items[0]):setCluster(c.items);
          return <g key={c.key} className={`grouped-transfer ${transferClass(c.items)}`} {...highlightEvents(c.items)} role="button" tabIndex={showTransfers||highlighted(c.items)?0:-1} data-quantity={c.quantity}
            data-seller={c.seller} data-buyer={c.buyer}
            aria-label={`${c.seller} sells ${c.quantity} ${symbol} to ${c.buyer} across ${c.items.length} grouped trades`}
            onClick={choose} onKeyDown={e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();choose();}}}>
            <title>{c.seller} → {c.buyer}: {c.quantity} shares across {c.items.length} trades. Select for individual executions.</title>
            <path className="transfer-link" d={path} fill="none" stroke={color(c.seller)} strokeWidth="2" markerEnd={`url(#transfer-${data.agents.indexOf(c.seller)})`}/>
            <path d={path} fill="none" stroke="transparent" strokeWidth="12"/>
            <text className="transfer-quantity" x={c.anchor+(c.bend-c.anchor)*.75+3} y={y(c.buyer)+(y(c.buyer)>y(c.seller)?-26:26)} fill={color(c.seller)}>+{count(c.quantity)}</text>
          </g>;
        })}
        {singles.flatMap(t=>[...new Set([t.buyer,t.seller])].filter(a=>agents.includes(a)).map(a=><g key={`${t.trade_id}:${a}`} className={`trade-node${highlighted([t])?" is-active":""}`} {...highlightEvents([t])} role="button" tabIndex={0} aria-label={`${a}: ${number(t.buyer===a?t.buyer_after:t.seller_after)} shares after trade ${t.trade_id}`} onClick={()=>setSelected(t)} onKeyDown={e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();setSelected(t);}}}>
          <title>{a}: {number(t.buyer===a?t.buyer_after:t.seller_after)} shares after this trade</title><circle cx={x(t.time_us)} cy={y(a)} r="14" fill="white" stroke={color(a)} strokeWidth="2"/><text x={x(t.time_us)} y={y(a)+4} textAnchor="middle">{count(t.buyer===a?t.buyer_after:t.seller_after)}</text>
        </g>))}
        {clusters.filter(group=>group.length>1).flatMap((group,index)=>agents.filter(a=>group.some(t=>t.buyer===a||t.seller===a)).map(a=>{
          const own=group.filter(t=>t.buyer===a||t.seller===a),last=own.at(-1)!;
          return <g key={`${index}:${a}`} className={`trade-node${highlighted(own)?" is-active":""}`} {...highlightEvents(own)} role="button" tabIndex={0} aria-label={`${a}: ${own.length} nearby trades; inspect executions`} onClick={()=>setCluster(own)} onKeyDown={e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();setCluster(own);}}}>
            <title>{a}: {number(last.buyer===a?last.buyer_after:last.seller_after)} shares after {own.length} trades</title><rect x={x(group[0].time_us)-19} y={y(a)-17} width="38" height="34" rx="9" fill="white" stroke={color(a)} strokeWidth="2"/><text x={x(group[0].time_us)} y={y(a)+4} textAnchor="middle">{count(last.buyer===a?last.buyer_after:last.seller_after)}</text><text x={x(group[0].time_us)} y={y(a)-24} textAnchor="middle">{own.length} trades</text>
          </g>;
        }))}
        {decisionGroups.map(group=>{const d=group[0],preview=()=>{setDecisionHover(group);void loadDecisions(group);},choose=()=>{void loadDecisions(group);group.length>1?setCluster(group):setSelected(d);};return <g key={d.id} className="decision-marker" role="button" tabIndex={0} aria-label={`${label(d.time_us)}: ${d.actor_id} ${group.length>1?`${group.length} decisions`:`decision ${Number(d.decision_index)+1}`}`} onMouseEnter={preview} onMouseLeave={()=>setDecisionHover(null)} onFocus={preview} onBlur={()=>setDecisionHover(null)} onClick={choose} onKeyDown={e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();choose();}}}>
          <rect x={x(d.time_us)-10} y={y(d.actor_id)+20} width="20" height="24" fill="transparent"/><path d={`M${x(d.time_us)},${y(d.actor_id)+24} l6,6 -6,6 -6,-6 z`} fill={color(d.actor_id)}/><title>{group.slice(0,20).map(item=>`${label(item.time_us)} · ${item.actor_id}: ${describeDecision(item)}`).join("\n")}</title>{group.length>1&&<text x={x(d.time_us)} y={y(d.actor_id)+52} textAnchor="middle">{group.length}</text>}
        </g>;})}
        <line className="summary-cursor" visibility={cursor!=null?"visible":"hidden"} x1={cursor??180} x2={cursor??180} y1="20" y2={agents.length*94+10} stroke="#17283d" strokeDasharray="4 4"/>
      </svg>}</div></div>
    {clusters.some(group=>group.length>1)&&<p>Nearby trades are grouped; boxes show final holdings and curved arrows show shares sold from one agent to another within the group. Opposite directions remain separate. Select an arrow or box to inspect the individual executions at their recorded times.</p>}
    {cluster&&<GroupDetails items={cluster} label={label} describe={describeDecision} choose={item=>{void loadDecisions([item]);setCluster(null);setSelected(item);}} close={()=>setCluster(null)}/>}
    {!trades.length&&<p>No executed trades for {symbol} in this range.</p>}
    <details><summary>Trades in this range ({trades.length})</summary><div className="summary-table"><table><thead><tr><th>Round / time</th><th>Seller</th><th>Buyer</th><th>Shares</th><th>Price</th><th>Inspect</th></tr></thead><tbody>{trades.slice(0,600).map(t=><tr key={t.trade_id}><td>{label(t.time_us)}</td><td>{t.seller}</td><td>{t.buyer}</td><td>{t.quantity}</td><td>{t.price_label||money(t.price,data.instruments[symbol])}</td><td><button onClick={()=>setSelected(t)}>Trade details</button></td></tr>)}</tbody></table>{trades.length>600&&<p>Narrow the range to inspect the remaining trades.</p>}</div></details>
    {selected&&<Details selected={decisionOverrides[selected.id]||selected} data={data} run={run} view={view} close={()=>setSelected(null)}/>}
  </section>;
}
