import { useState } from "react";
import type { RecordData } from "../../types";

export function recordedMarketContext(prompt: string): RecordData | null {
  // The framework writes the context as a single JSON line after the task.
  const marker="\nContext: ";
  const index=prompt?.lastIndexOf(marker) ?? -1;
  if(index<0)return null;
  try {
    const context=JSON.parse(prompt.slice(index+marker.length));
    return context?.actor_id && Array.isArray(context.assets) ? context : null;
  } catch { return null; }
}

export function MarketInputs({context:c}:{context:RecordData}) {
  const [full,setFull]=useState(false);
  return <section className="market-inputs" aria-label="Recorded market inputs">
    <p>Observed by <strong>{c.actor_id}</strong> for decision {Number(c.decision_index)+1}. Prices and marginal values are in minor currency units per share. Quantities are shares.</p>
    {c.assets.map((asset:RecordData)=>{
      const symbol=asset.asset_id, position=c.account?.positions?.find((p:RecordData)=>p.symbol===symbol);
      const schedule=c.private_schedules?.find((s:RecordData)=>s.symbol===symbol);
      const orders=c.orders?.filter((o:RecordData)=>o.asset_id===symbol && ["open","pending","dormant"].includes(o.status));
      const levels=(items:RecordData[]|undefined)=>items?.map(l=>l.price+" × "+l.quantity).join(" · ") || (items?"None visible":"Unavailable");
      return <section key={symbol}><h4>{asset.ticker || symbol}</h4><dl className="summary-facts">
        <div><dt>Visible bids · price × shares</dt><dd>{levels(asset.bids)}</dd></div>
        <div><dt>Visible asks · price × shares</dt><dd>{levels(asset.asks)}</dd></div>
        <div><dt>{schedule?.side==="buy"?"Marginal values":"Marginal costs"} · next lots in order</dt><dd>{schedule ? schedule.next_values_minor.join(", ") || "Schedule exhausted" : "No marginal schedule supplied"}</dd></div>
        <div><dt>Inventory · shares</dt><dd>{position ? position.quantity+" held · "+position.reserved+" reserved · "+position.available_quantity+" available" : "Unavailable"}</dd></div>
        <div><dt>Order increments</dt><dd>{asset.lot_size} shares per lot · tick {asset.tick_size} minor units</dd></div>
        <div><dt>Own active orders</dt><dd>{orders?.length ? <ul>{orders.map((o:RecordData)=><li key={o.order_id}>{o.side} {o.remaining} at {o.price??"market"} · {o.status} · {o.order_id}</li>)}</ul> : orders?"None":"Unavailable"}</dd></div>
      </dl></section>;
    })}
    <details onToggle={e=>setFull(e.currentTarget.open)}><summary>All recorded observation fields</summary>{full&&<pre>{JSON.stringify(c,null,2)}</pre>}</details>
  </section>;
}
