import { useCallback, useEffect } from "react";
import { Panel, Status, useResource } from "./components";
import { api, panels, post, q, query } from "./runtime";
import { listPage } from "./navigation";
import type { Navigation, PageState, RecordData, Run } from "./types";
import { RunView } from "./run-view";
import { experimentRenderers } from "./presentation/registry";
import { compileCapabilities } from "./presentation/compile";

type Navigate = (page: PageState) => void;
export function RunScreen({
  page,
  navigate,
  revision,
}: {
  page: PageState;
  navigate: Navigate;
  revision: number;
}) {
  const resource = useResource(
    async (signal) => {
      const pending = q.pendingRun?.id === page.run ? q.pendingRun : null;
      q.pendingRun = null;
      const view =
        pending?.view ||
        (
          await api("/read-views", {
            method: "POST",
            body: JSON.stringify({ run_ids: [page.run] }),
            signal,
          })
        ).data;
      if (signal.aborted) throw new DOMException("Aborted", "AbortError");
      const explanation = await api("/experiment-summary", {
        method: "POST",
        body: JSON.stringify({ run_ids: [page.run], view }),
        signal,
      });
      const run = explanation.data.runs.find(
        (r: Run) => r.id === page.run,
      ) as Run;
      if (!run) throw new Error("Selected run is unavailable.");
      return { run, view, explanation };
    },
    [page.run, revision],
  );
  const data = resource.data;
  const experimentId = data?.run.experiment_id;
  const hierarchy = useResource(async signal => experimentId
    ? (await api<Navigation>(`/experiments/${experimentId}/navigation`, {signal})).data
    : undefined, [experimentId, revision]);
  const navigation = hierarchy.data?.experiment.id === experimentId ? hierarchy.data : undefined;
  return (
    <Status loading={resource.loading} error={resource.error}>
      {data && (
        <>
          <nav id="breadcrumbs" aria-label="Breadcrumb">
            <button onClick={() => navigate({ screen: "experiments" })}>
              Experiments
            </button>
            <span>/</span>
            <button
              onClick={() =>
                navigate({
                  experiment: data.run.experiment_id,
                  experimentTab: "Results",
                })
              }
            >
              {navigation?.experiment.name || "Experiment"}
            </button>
            <span>/</span>
            <button
              onClick={() =>
                navigate({
                  experiment: data.run.experiment_id,
                  arm: data.run.arm,
                  experimentTab: "Runs",
                })
              }
            >
              {navigation?.arms.find((a) => a.key === data.run.arm)
                ?.label || data.run.arm}
            </button>
            <span>/</span>
            <span aria-current="page">
              {data.run.name} · seed {data.run.continuation_seed}
            </span>
          </nav>
          <div className="run-switcher">
            <label>
              Switch run
              <select
                aria-label="Switch run"
                value={data.run.id}
                onChange={(e) =>
                  navigate({
                    ...q.state.page,
                    run: e.target.value,
                    event: null,
                    tab: 0,
                  })
                }
              >
                {(navigation?.runs || [data.run]).map((r) => (
                  <option key={r.id} value={r.id}>
                    {navigation?.arms.find((a) => a.key === r.arm)
                      ?.label || r.arm}{" "}
                    · seed {r.continuation_seed} · {r.name} · {r.status}
                  </option>
                ))}
              </select>
            </label>
            {hierarchy.error && (
              <small>
                Full hierarchy is unavailable; use All runs and filters for
                other runs.
              </small>
            )}
          </div>
          {navigation?.arms.find((a) => a.key === data.run.arm)
            ?.description !== data.run.config_json?.description &&
            data.run.config_json?.description && (
              <p id="run-hierarchy" className="muted">
                {
                  navigation?.arms.find((a) => a.key === data.run.arm)
                    ?.description
                }
              </p>
            )}
          <RunView
            key={data.run.id + revision}
            run={data.run}
            view={data.view}
            explanation={data.explanation}
            navigate={navigate}
          />
        </>
      )}
    </Status>
  );
}

export function Results({ id }: { id: string }) {
  const mount = useCallback(
    async (_root: HTMLElement, current: () => boolean) => {
      q.state.experiment = id;
      await panels.openStory(id, current);
    },
    [id],
  );
  const capability=useResource(async signal=>compileCapabilities((await api(`/experiments/${id}/presentation-capabilities`,{signal})).data),[id]);
  const extension=capability.data?.experiment_extension;
  const Renderer=extension?experimentRenderers.get(extension.key):undefined;
  return <><Panel id="story" className="story" mount={mount}/>{Renderer&&<Renderer key={id} id={id}/>} {extension&&!Renderer&&<p>Registered experiment view unavailable.</p>}</>;
}

export function Comparison({
  page,
  navigate,
  revision,
}: {
  page: PageState;
  navigate: Navigate;
  revision: number;
}) {
  const mount = useCallback(async () => {
    q.closeComparison = () => navigate(listPage(q.state.page));
    await panels.compareRuns(page.comparison);
  }, [JSON.stringify(page.comparison), revision]);
  useEffect(
    () => () => {
      ++q.state.detailEpoch;
      q.state.view = null;
    },
    [JSON.stringify(page.comparison), revision],
  );
  return (
    <>
      <nav id="breadcrumbs" aria-label="Breadcrumb">
        <button onClick={() => navigate(listPage(page))}>Back to runs</button>
        <span>/</span>
        <span aria-current="page">
          Comparison · {page.comparison?.length} runs
        </span>
      </nav>
      <Panel
        id="comparison"
        className="detail comparison-workspace"
        mount={mount}
      />
    </>
  );
}
