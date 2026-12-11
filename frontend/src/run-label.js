export function runLabel(run) {
  const seed=run.continuation_seed??run.seed??run.config_json?.engine?.seed;
  return [run.arm&&run.arm!=="default"?run.arm:run.name||run.arm||"Run",seed!=null?`seed ${seed}`:null,(run.id||run.run_id)?.slice(0,8)].filter(Boolean).join(" · ");
}
