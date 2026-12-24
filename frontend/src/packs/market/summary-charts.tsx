import { api, query } from "../../runtime";
import { Status, useResource } from "../../components";
import type { RecordData, Run } from "../../types";

type ChartProps={title:string;units:string;points:RecordData[];x:(time:string|number)=>number;cursor:number|null;setCursor:(x:number)=>void;choose:(time:string|number)=>void;label:(time:string|number)=>string;bars?:boolean};
export function SummaryChart({title,units,points,x,cursor,setCursor,choose,label,bars=false}:ChartProps) {
  const valid=points.filter(p=>p.value!=null&&Number.isFinite(Number(p.value)));
  const min=Math.min(0,...valid.map(p=>Number(p.value))),max=Math.max(0,...valid.map(p=>Number(p.value)));
  const y=(v:number)=>110-(v-min)/(max-min||1)*85;
  const segments:string[]=[];let segment="";
  for(const point of points){if(point.value==null){if(segment)segments.push(segment);segment="";}else segment+=`${segment?" L":"M"}${x(point.time_us)},${y(Number(point.value))}`;}
  if(segment)segments.push(segment);
  return <section className="summary-metric" aria-label={`${title} over recorded time`}><h3>{title} <small>{units}</small></h3>
    {!valid.length?<p>No recorded measurements for this selection.</p>:<svg viewBox="0 0 1100 140" aria-label={`${title} chart`} onMouseMove={e=>{const box=e.currentTarget.getBoundingClientRect();setCursor(Math.max(180,Math.min(1060,(e.clientX-box.left)/box.width*1100)));}}>
      {[...new Set([min,max])].map((v,i)=><g key={i}><text x="165" y={y(v)+4} textAnchor="end">{v.toLocaleString(undefined,{maximumFractionDigits:2})}</text><line x1="180" x2="1060" y1={y(v)} y2={y(v)} stroke="#dce3ee"/></g>)}
      {!bars&&segments.map((path,i)=><path key={i} d={path} fill="none" stroke="#2459a6" strokeWidth="2"/>)}
      {valid.map((p,i)=><g key={i} role="button" tabIndex={0} aria-label={`${label(p.time_us)}: ${Number(p.value).toLocaleString(undefined,{maximumFractionDigits:2})} ${units}`} onClick={()=>choose(p.time_us)} onKeyDown={e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();choose(p.time_us);}}}>
        <title>{label(p.time_us)} · {Number(p.value).toLocaleString(undefined,{maximumFractionDigits:2})} {units}</title>
        {bars?<line x1={x(p.time_us)} x2={x(p.time_us)} y1={y(0)} y2={y(Number(p.value))} stroke="#20817c" strokeWidth="8"/>:<circle cx={x(p.time_us)} cy={y(Number(p.value))} r="3" fill="#2459a6"/>}
        <circle cx={x(p.time_us)} cy={y(Number(p.value))} r="9" fill="transparent"/>
      </g>)}
      <line className="summary-cursor" visibility={cursor!=null?"visible":"hidden"} x1={cursor??180} x2={cursor??180} y1="20" y2="120" stroke="#17283d" strokeDasharray="4 4"/>
    </svg>}
  </section>;
}

export function RecordedMetric({run,view,metricKey,start,end,...chart}:{run:Run;view:RecordData;metricKey:string;start:string;end:string}&Omit<ChartProps,"points"|"units">) {
  const result=useResource(signal=>api(`/runs/${run.id}/metric-series?${query({view,metric_key:metricKey,start_us:start,end_us:end,points:500})}`,{signal}),[run.id,view,metricKey,start,end]);
  const data=result.data?.data,definition=data?.definition;
  const points=(data?.points||[]).map((p:RecordData)=>({...p,value:p.value==null?null:Number(p.value)/(definition?.display_divisor||1)}));
  return <Status {...result}>{data&&<><SummaryChart {...chart} units={definition?.display_units||definition?.units||""} points={points}/>
    {definition?.description&&<details className="metric-definition"><summary>Metric definition and sampling</summary><p>{definition.description}</p><p>Up to 500 recorded points in this range. Lines connect available measurements; gaps remain gaps.</p></details>}</>}</Status>;
}
