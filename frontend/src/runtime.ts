import { runtime, panels as renderers } from "./core.js";
import inspection from "./renderers/inspection.js";
import activity from "./renderers/activity.js";
import overview from "./renderers/overview.js";
import charts from "./renderers/experiment-charts.js";
import timeline from "./renderers/story-timeline.js";
import story from "./renderers/story.js";
import technical from "./renderers/technical.js";
import branching from "./renderers/branching.js";
import type { ApiError, Envelope, RecordData } from "./types";

// Imperative SVG/evidence renderers own only their mounted subtree. React owns
// navigation and surrounding layout. These adapters preserve exact evidence.
export const q: RecordData = runtime;
export const panels: RecordData = renderers;
export const api = <T = RecordData>(
  path: string,
  options: RequestInit = {},
): Promise<Envelope<T>> => q.api(path, options);
export const post = <T = RecordData>(
  path: string,
  body: unknown,
): Promise<Envelope<T>> =>
  api<T>(path, { method: "POST", body: JSON.stringify(body) });
export const query = (values: RecordData): string => q.query(values);
export function initialize(notice: (message: string) => void) {
  q.notice = notice;
  q.failure = (error: ApiError) => {
    if (error.stale || error.name === "AbortError") return;
    notice(error.message);
    if (error.status === 409) {
      q.state.view = null;
      for (const id of ["detail", "comparison", "story"]) {
        const root = document.getElementById(id);
        if (root) {
          root.inert = true;
          root.dataset.stale = "true";
        }
      }
    }
  };
  q.selection = () => {};
  technical(q);
  for (const register of [
    inspection,
    activity,
    overview,
    charts,
    timeline,
    story,
    branching,
  ])
    register(q, panels);
  // Stable integration facade for browser automation and recorded evidence links.
  Object.assign(window, { quorum: q });
}
