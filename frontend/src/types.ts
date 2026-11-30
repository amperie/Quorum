// Scenario-owned records are intentionally extensible at the renderer boundary.
export type RecordData = Record<string, any>;
export interface Envelope<T> {
  data: T;
  page?: { next_cursor: string | null };
  meta?: { revision: string };
}
export interface Experiment {
  id: string;
  name: string;
  description?: string;
  scenario: string;
  config_json?: RecordData;
}
export interface Run extends RecordData {
  id: string;
  name: string;
  experiment_id: string;
  arm: string;
  status: string;
  continuation_seed: string;
  horizon: string;
}
export interface Arm {
  key: string;
  label: string;
  description: string;
}
export interface Navigation {
  experiment: Experiment;
  arms: Arm[];
  runs: Run[];
}
export interface PageState extends RecordData {
  screen?: string;
  experiment?: string;
  arm?: string;
  run?: string | null;
  comparison?: string[] | null;
  experimentTab?: string;
}
export interface ApiError extends Error {
  status?: number;
  stale?: boolean;
}
