import { schema } from "./generated";
import type { MetricModel, ResearchView, Section, UiCapabilities } from "./generated";

// Only the published, generated schema is evaluated. Never compile or evaluate pack code.
type Schema = {
  $ref?: string; $defs?: Record<string, Schema>; type?: string; const?: unknown;
  enum?: unknown[]; anyOf?: Schema[]; properties?: Record<string, Schema>;
  required?: string[]; additionalProperties?: boolean; items?: Schema;
  minLength?: number; maxLength?: number; pattern?: string; maxItems?: number;
  minimum?: number; exclusiveMinimum?: number;
};
const contract = schema as Schema;

function valid(value: unknown, rule: Schema): boolean {
  if (rule.$ref) {
    const target = contract.$defs?.[rule.$ref.slice("#/$defs/".length)];
    return !!target && valid(value, target);
  }
  if (rule.const !== undefined && value !== rule.const) return false;
  if (rule.enum && !rule.enum.includes(value)) return false;
  if (rule.anyOf) return rule.anyOf.some(option => valid(value, option));
  if (rule.type === "null") return value === null;
  if (rule.type === "string") return typeof value === "string" &&
    [...value].length >= (rule.minLength ?? 0) && [...value].length <= (rule.maxLength ?? Infinity) && (!rule.pattern || new RegExp(rule.pattern).test(value));
  if (rule.type === "number" || rule.type === "integer") return typeof value === "number" && Number.isFinite(value) &&
    (rule.type !== "integer" || Number.isInteger(value)) && value >= (rule.minimum ?? -Infinity) && value > (rule.exclusiveMinimum ?? -Infinity);
  if (rule.type === "array") return Array.isArray(value) && value.length <= (rule.maxItems ?? Infinity) &&
    !!rule.items && value.every(item => valid(item, rule.items!));
  if (rule.type === "object") {
    if (value === null || typeof value !== "object" || Array.isArray(value)) return false;
    const record = value as Record<string, unknown>;
    return (rule.required ?? []).every(key => Object.hasOwn(record, key)) && Object.keys(record).every(key =>
      Object.hasOwn(rule.properties ?? {}, key) ? valid(record[key], rule.properties![key]) : rule.additionalProperties !== false);
  }
  return rule.const !== undefined || !!rule.enum;
}

export type CompiledMetric = { section: Section; model: MetricModel };
export type CompiledView = { ui: UiCapabilities; question: string; limitations: string[]; primary: CompiledMetric[]; context: CompiledMetric[]; advanced: CompiledMetric[] };

export function compileResearchView(input: unknown, runId: string, revision: string): CompiledView | null {
  if (!valid(input, contract)) return null;
  const view = input as ResearchView;
  if (view.run_id !== runId || view.revision !== revision) return null;
  const models = new Map(view.models.map(model => [model.id, model]));
  if (models.size !== view.models.length || view.sections.length !== models.size ||
      new Set(view.sections.map(s => s.id)).size !== view.sections.length ||
      new Set(view.sections.map(s => s.model_ref)).size !== models.size ||
      view.models.some(m => (m.value === null) !== (m.reason !== null) || (m.value !== null && !m.evidence) || (m.unit === "boolean" && m.value !== null && m.value !== 0 && m.value !== 1))) return null;
  if (new Set(view.ui.panel_slots.map(s=>s.key)).size !== view.ui.panel_slots.length) return null;
  const result: CompiledView = { ui: view.ui, question: view.question, limitations: view.limitations, primary: [], context: [], advanced: [] };
  for (const section of view.sections) {
    const model = models.get(section.model_ref);
    if (!model || (section.priority === "advanced") !== (section.disclosure === "on_demand")) return null;
    result[section.priority].push({section, model});
  }
  if (result.primary.length > 1 || result.context.length > 4) return null;
  return result;
}

export function compileCapabilities(input: unknown): UiCapabilities | null {
  const rule=contract.$defs?.UiCapabilities;
  if(!rule||!valid(input,rule)) return null;
  const ui=input as UiCapabilities;
  return new Set(ui.panel_slots.map(s=>s.key)).size===ui.panel_slots.length?ui:null;
}

export function panelsIn<T extends {key:string}>(panels:T[], ui:UiCapabilities|undefined, placement:"results"|"timeline"):T[] {
  const slots=new Map(ui?.panel_slots.map(slot=>[slot.key,slot.placement])||[]);
  return panels.filter(panel=>(slots.get(panel.key)||"results")===placement);
}
