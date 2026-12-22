import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { MarketInputs, recordedMarketContext } from "./market-inputs";

it("uses the final observation and separates active commitments from terminal orders",()=>{
  const snapshot={actor_id:"seller_4",decision_index:2,assets:[{asset_id:"ACME",lot_size:1,tick_size:5,bids:[{price:10125,quantity:3}],asks:[]}],
    private_schedules:[{symbol:"ACME",side:"sell",next_values_minor:[9500,9750]}],
    account:{positions:[{symbol:"ACME",quantity:8,reserved:2,available_quantity:6}]},
    orders:[{asset_id:"ACME",order_id:"original",side:"sell",remaining:2,price:10500,status:"open"},
      {asset_id:"ACME",order_id:"terminal-order",status:"filled"}],peer_messages:[{text:"Context: {}"}]};
  const context=recordedMarketContext('Instructions\nContext: {"actor_id":"other","assets":[]}\nContext: '+JSON.stringify(snapshot));
  expect(context).toEqual(snapshot);
  const html=renderToStaticMarkup(<MarketInputs context={context!}/>);
  for(const text of ["10125 × 3","9500, 9750","8 held · 2 reserved · 6 available","original","minor currency units per share"])expect(html).toContain(text);
  expect(html).not.toContain("terminal-order");
  expect(recordedMarketContext("legacy prompt")).toBeNull();
});
