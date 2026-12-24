import { useEffect, useRef, useState } from "react";
import { api, panels, q, query } from "./runtime";
import type { PageState, RecordData, Run } from "./types";
import { listPage } from "./navigation";
import { formatOutcome } from "./format";
import { plannedRounds } from "./decision-axis";
import { AgentState } from "./agent-state";
import { runRenderers } from "./presentation/registry";
import { AgentsSpaces } from "./agents-spaces";
import { TimelinePanels, TaskPanels } from "./task-panels";
import { CriticalRun } from "./critical-run";
import { RunSummary } from "./run-summary";
import { RunOutcomes } from "./run-outcomes";
import { compileResearchView, panelsIn } from "./presentation/compile";
import { ResearchAnswer } from "./presentation/research-answer";

export function RunView(props: {run: Run; view: RecordData; explanation: RecordData; navigate: (page: PageState) => void}) {
  return props.run.analysis_coverage && props.run.analysis_coverage.history !== "materialized"
    ? <CriticalRun {...props}/> : <FullRunView {...props}/>;
}

function FullRunView({
  run,
  view,
  explanation,
  navigate,
}: {
  run: Run;
  view: RecordData;
  explanation: RecordData;
  navigate: (page: PageState) => void;
}) {
  const [tab, setTab] = useState<number>(
    [0, 1, 2, 3, 4, 5, 6, 7, 8].includes(q.state.page?.tab) ? q.state.page.tab : 0,
  );
  const [summaryOpened,setSummaryOpened]=useState(tab===0);
  useEffect(()=>{if(tab===0)setSummaryOpened(true);},[tab]);
  const [outcomeLabel, setOutcomeLabel] = useState("Outcomes");
  const [decisionAxis, setDecisionAxis] = useState<RecordData|null>(null);
  const [axisMode, setAxisMode] = useState("steps");
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const tabs = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(()=>heading.current?.focus(),[run.id]);
  useEffect(() => {
    const element = tabs.current!;
    const update = () =>
      element
        .closest<HTMLElement>(".run-workspace")!
        .style.setProperty(
          "--run-tabs-height",
          `${element.getBoundingClientRect().height}px`,
        );
    const observer = new ResizeObserver(update);
    observer.observe(element);
    update();
    return () => observer.disconnect();
  }, []);
  const filters = useRef<HTMLDivElement>(null),
    overview = useRef<HTMLDivElement>(null),
    activity = useRef<HTMLDivElement>(null),
    charts = useRef<HTMLDivElement>(null),
    advanced = useRef<HTMLDivElement>(null),
    states = useRef<HTMLDivElement>(null),
    branch = useRef<HTMLDivElement>(null);
  const controller = useRef<RecordData>({});
  const data = explanation.data,
    condition = data.presentation?.conditions.find(
      (c: RecordData) => c.key === run.arm,
    );
  const compiled = compileResearchView(data.research_views?.[run.id],run.id,view.revision);
  const declaredPanels=(data.presentation?.panels||[]) as Array<RecordData & {key:string}>;
  const resultPanels=panelsIn(declaredPanels,compiled?.ui,"results");
  const timelinePanels=panelsIn(declaredPanels,compiled?.ui,"timeline");
  const extension=compiled?.ui.run_extension;
  const RunExtension=extension?runRenderers.get(extension.key):undefined;
  useEffect(() => {
    const epoch = ++q.state.detailEpoch;
    q.state.active = run.id;
    q.state.view = view;
    q.state.metricDefinitions = new Map();
    q.state.pages = {};
    let alive = true,
      selection: RecordData | null = null,
      activityControl: RecordData | null = null,
      overviewControl: RecordData | null = null;
    const current = () =>
      alive && epoch === q.state.detailEpoch && q.state.view === view;
    const jobs = new Map<string, Promise<unknown>>();
    const once = (key: string, load: () => Promise<unknown>) => {
      if (!jobs.has(key))
        jobs.set(
          key,
          load().catch((e) => {
            jobs.delete(key);
            throw e;
          }),
        );
      return jobs.get(key)!;
    };
    const loadActivity = () =>
      once("activity", async () => {
        activityControl = await panels.mountActivity(
          activity.current,
          { ...run, presentation: data.presentation },
          view,
          epoch,
          selection,
        );
        if (current() && selection) await activityControl?.filter(selection);
      });
    const loadCharts = () =>
      once("charts", () =>
        panels
          .mountRunCharts(
            charts.current,
            { ...run, decision_axis: selection?.decision_axis, axis_mode: selection?.axis_mode },
            view,
            epoch,
            async (time: string) => {
              if (overviewControl) await overviewControl.jump(time);
              if (current() && activityControl)
                await activityControl.jump(time);
            },
          )
          .then(() => {
            if (selection && current())
              charts.current?.dispatchEvent(
                new CustomEvent("quorum:range", { detail: selection }),
              );
          }),
      );
    const loadTechnical = () =>
      once("technical", async () => {
        const [metrics, artifacts, lineage] = await Promise.all([
          api(
            `/runs/${run.id}/metrics?${query({ view, limit: Math.min(50, q.limit()) })}`,
          ),
          api(
            `/runs/${run.id}/artifacts?${query({ view, limit: Math.min(20, q.limit()) })}`,
          ),
          api(`/runs/${run.id}/lineage?${query({ view })}`),
        ]);
        if (!current()) return;
        q.state.pages = {
          metrics: metrics.page?.next_cursor,
          artifacts: artifacts.page?.next_cursor,
        };
        q.state.evidencePaged = {};
        q.state.pageLimits = {
          metrics: Math.min(50, q.limit()),
          artifacts: Math.min(20, q.limit()),
        };
        q.$("run-provenance").replaceChildren(
          q.evidenceDetails("Run ID, configuration and provenance", run),
        );
        q.$("metrics").replaceChildren();
        q.$("artifacts").replaceChildren();
        q.$("lineage").replaceChildren();
        await q.renderMetrics(metrics.data, epoch);
        if (!current()) return;
        q.renderArtifacts(artifacts.data);
        q.renderLineage(lineage);
        q.updateMore();
      });
    const loadOverview = () => once("overview", async () => {
      overviewControl = await panels.mountOverview(
        overview.current,
        { ...run, presentation: data.presentation },
        view,
        epoch,
        async (chosen: RecordData) => {
          selection = chosen;
          if (!current()) return;
          setDecisionAxis(chosen.decision_axis);
          setAxisMode(chosen.axis_mode);
          setOutcomeLabel(
            overview.current!.dataset.analysisLabel || "Outcomes",
          );
          if (activityControl) await activityControl.filter(chosen);
          if (!current() || selection !== chosen) return;
          charts.current?.dispatchEvent(
            new CustomEvent("quorum:range", { detail: chosen }),
          );
        },
        async (event: RecordData) => {
          setTab(1);
          q.savePage({ tab: 1 });
          await loadActivity();
          if (current()) await activityControl?.choose(event);
        },
        filters.current,
      );
    });
    const filtering = (event: Event) => {
      for (const root of [
        activity.current,
        charts.current,
        overview.current,
      ]) {
        if (root) {
          root.inert = (event as CustomEvent).detail;
          root.setAttribute("aria-busy", String((event as CustomEvent).detail));
        }
      }
    };
    const filterRoot = filters.current!;
    filterRoot.addEventListener("quorum:filtering", filtering);
    controller.current = {
      current,
      inspectInventory: async (event: RecordData) => {
        await loadActivity();
        const response = await api(`/runs/${event.source_run_id}/events/${event.id}?${query({ view })}`);
        if (current()) await activityControl?.choose(response.data);
      },
      load: async (index: number) => {
        // Technical records are independent of optional semantic projections.
        // A missing provider or failed overview must never block exact evidence.
        if (index === 2) {
          await loadTechnical();
          return;
        }
        await loadOverview();
        if (!current()) return;
        if (index === 1) await loadActivity();
        else if (index === 3) await loadCharts();
      },
      advanced: () =>
        once("advanced", () =>
          panels.mountInspection(
            run,
            view,
            epoch,
            false,
            data.presentation?.event_labels || {},
            advanced.current,
          ),
        ),
      states: () =>
        once("states", () =>
          panels.mountStateChanges(states.current, {...run, decision_axis: selection?.decision_axis, axis_mode: selection?.axis_mode}, view, epoch),
        ),
    };
    void panels
      .mountBranchControls(run, epoch, branch.current)
      .catch(q.failure);
    const saved = q.state.page?.event;
    if (saved && tab !== 2)
      void (async () => {
        await loadOverview();
        await loadActivity();
        const event = (
          await api(
            `/runs/${encodeURIComponent(saved.run)}/events/${encodeURIComponent(saved.id)}?${query({ view })}`,
          )
        ).data;
        if (current())
          await (activityControl as RecordData | null)?.choose(event);
      })().catch(q.failure);
    return () => {
      alive = false;
      ++q.state.detailEpoch;
      q.state.view = null;
      filterRoot.removeEventListener("quorum:filtering", filtering);
    };
  }, [run.id, view]);
  useEffect(() => {
    setError("");
    q.savePage({ tab });
    let alive = true;
    controller.current.load(tab).catch((e: Error) => {
      if (alive && controller.current.current()) {
        setError(e.message);
        q.failure(e);
      }
    });
    return () => {
      alive = false;
    };
  }, [tab, retry, run.id, view]);
  const change = (index: number) => {
    if (q.state.view) q.notice("");
    q.savePage({ tab: index });
    setTab(index);
    if (index === tab) setRetry((n) => n + 1);
  };
  return (
    <section id="detail" className="detail run-workspace" data-tab={tab}>
      <div className="detail-heading">
        <div>
          <div className="eyebrow">
            INDIVIDUAL RUN · {condition?.label || run.arm}
          </div>
          <h1 id="run-title" ref={heading} tabIndex={-1}>
            {run.config_json?.display_name || run.name || "Recorded run"}
          </h1>
          <code id="run-identity" hidden>
            {run.id}
          </code>
        </div>
        <button
          id="close-detail"
          onClick={() => navigate(listPage(q.state.page))}
        >
          Back to runs
        </button>
      </div>
      {(run.config_json?.description || run.metadata_json?.description || condition?.description || !compiled) && <p id="run-description">
        {run.config_json?.description || run.metadata_json?.description || condition?.description ||
          data.presentation?.question || "Inspect outcomes and the evidence behind them."}
      </p>}
      <div id="run-facts" className="facts">
        {[["Status", run.recording_error ? "Recovery required" : run.status], ["Seed", run.continuation_seed],
          ...(run.analysis_coverage?.critical && run.analysis_coverage.critical !== "available" ? [["Analysis", run.analysis_coverage.critical]] : [])]
          .map(([label,value]) => <div key={label} className="fact"><small>{label}</small><span>{value}</span></div>)}
        <details className="run-recording-facts"><summary>Run &amp; recording details</summary><div className="recording-facts-grid">
          {[
            ...(run.analysis_coverage ? [["Analysis", run.analysis_coverage.critical], ["Archive", run.analysis_coverage.archive], ["History", run.analysis_coverage.history]] : []),
            ["Planned rounds", plannedRounds(run.config_json) ?? "Not recorded"],
            ["Elapsed run time", run.elapsed_seconds == null ? "Not recorded" : q.formatTimeNumber(run.elapsed_seconds) + " s"],
          ].map(([label,value]) => <div key={label} className="fact"><small>{label}</small><span>{value}</span></div>)}
        </div></details>
      </div>
      <nav
        ref={tabs}
        id="run-tabs"
        className="workspace-tabs story-tabs"
        aria-label="Run detail views"
      >
        {[
          [0, "Overview"],
          [1, "Timeline & decisions"],
          [7, "Agents & spaces"],
          [5, data.presentation?.state_history_label || "Agent state"],
          [3, "Charts"],
          [4, outcomeLabel],
          ...(resultPanels.length ? [[8, "Results & evidence"]] : []),
          ...(extension ? [[6, extension.label]] : []),
          [2, "Technical evidence"],
        ].map(([index, label]) => (
          <button
            key={index}
            className={tab === index ? "active" : ""}
            aria-pressed={tab === index}
            onClick={() => change(Number(index))}
          >
            {label}
          </button>
        ))}
      </nav>
      <section id="run-overview" hidden={tab !== 0}>
        {compiled ? <ResearchAnswer view={compiled} run={run} readView={view} onEvidence={()=>change(2)}/> : <>
        <h2>What this run tells us</h2>
        {!data.presentation && <p>Scenario presentation is unavailable for this recording. Use the timeline and technical evidence to inspect the original records.</p>}
        <p>
          {run.status === "completed"
            ? "This run completed. Results describe this execution; use experiment Results for supported comparisons."
            : `This run is ${run.status}. Evidence may be partial.`}
        </p>
        {data.execution_modes?.length > 0 && (
          <p>Recorded execution: {data.execution_modes.join(", ")}</p>
        )}
        {data.execution_modes?.some((mode: string) => mode !== "live") && (
          <p className="muted">{data.execution_note}</p>
        )}
        <div className="run-outcomes">
          {(data.outcomes?.[run.id] || []).map(
            (outcome: RecordData, index: number) => (
              <section className="run-outcome" key={index}>
                <h3>{outcome.label}</h3>
                <strong>{formatOutcome(outcome, run)}</strong>
                <p>
                  {outcome.value == null ? outcome.reason : outcome.description}
                </p>
                <small>{outcome.scope}</small>
                {(outcome.artifact_id || outcome.metric_id) && (
                  <small>
                    Source: recorded evidence · inspect under Technical evidence
                  </small>
                )}
              </section>
            ),
          )}
        </div>
        </>}
      </section>
      <div ref={branch} />
      {run.recording_error && <p role="alert">{run.recording_error}</p>}
      {run.recording_pending && <p role="status">Evidence has not been published yet. Local stopped recordings are recovered automatically; recordings on another host must be recovered there before deletion. Refresh to see the latest status.</p>}
      {tab === 6 && (RunExtension?<RunExtension runId={run.id} view={view} axis={decisionAxis} horizon={run.horizon} axisMode={axisMode}/>:<p>Registered view unavailable. Use recorded outcomes and technical evidence.</p>)}
      {tab === 7 && <AgentsSpaces key={run.id} run={run} view={view} axis={decisionAxis} />}
      {tab === 8 && <TaskPanels key={run.id} runId={run.id} view={view} panels={resultPanels} />}
      <div ref={filters} className="shared-filters" hidden={tab === 2 || tab === 4 || tab === 6 || tab === 7 || tab === 8} />
      <p className="scope-note" hidden={tab === 2 || tab === 4 || tab === 6 || tab === 7 || tab === 8}>
        Time and participant filters apply to activity and participant
        summaries. Charts use the time window and their declared series scope.
        Full-run results and technical evidence remain unchanged.
      </p>

      {error && (
        <p role="alert">
          Could not load this view: {error}{" "}
          <button onClick={() => setRetry((n) => n + 1)}>Retry view</button>
        </p>
      )}
      <section id="run-context" hidden={tab !== 0}>
        {summaryOpened && <RunSummary run={run} view={view}/>}
        <div ref={overview} className="scale-overview" />
        <details
          className="state-changes"
          onToggle={(e) => {
            if (e.currentTarget.open)
              controller.current.states().catch(q.failure);
          }}
        >
          <summary>Recorded state changes</summary>
          <div ref={states} />
        </details>
      </section>
      <section id="inspection-mount" hidden={tab !== 1}>
        <button onClick={() => change(5)}>Explore {data.presentation?.state_history_label || "agent state"} over time</button>
        <div ref={activity} className="run-activity" />
        {tab === 1 && <TimelinePanels runId={run.id} view={view} panels={timelinePanels}/>}
        <details
          onToggle={(e) => {
            if (e.currentTarget.open)
              controller.current.advanced().catch(q.failure);
          }}
        >
          <summary>Advanced timeline inspection</summary>
          <div ref={advanced} />
        </details>
      </section>
      {tab === 5 && <AgentState run={{...run, decision_axis: decisionAxis, axis_mode: axisMode}} view={view} title={data.presentation?.state_history_label || "Agent state"} inspect={event => {
        change(1);
        void controller.current.inspectInventory(event).catch(q.failure);
      }} />}
      <section className="extra-run-pane" hidden={tab !== 3}>
        <p className="muted">
          Charts follow the shared time window. Event filters do not recompute
          recorded measurements.
        </p>
        <div ref={charts} className="run-charts" />
      </section>
      <section className="extra-run-pane" hidden={tab !== 4}>
        {tab === 4 && <RunOutcomes run={run} view={view}/>}
      </section>
      <section id="run-technical" hidden={tab !== 2}>
        <div id="run-provenance" />
        <div className="detail-grid">
          <section>
            <h2>Metrics</h2>
            <div id="metrics" />
            <button
              id="more-metrics"
              hidden
              onClick={() => q.moreEvidence("metrics").catch(q.failure)}
            >
              Next metric page
            </button>
            <button
              id="first-metrics"
              onClick={() => q.moreEvidence("metrics", true).catch(q.failure)}
            >
              First metric page
            </button>
          </section>
          <section>
            <h2>Recorded files</h2>
            <p className="muted">
              Model inputs and responses are also available from selected
              decisions.
            </p>
            <div id="artifacts" />
            <button
              id="more-artifacts"
              hidden
              onClick={() => q.moreEvidence("artifacts").catch(q.failure)}
            >
              Next file page
            </button>
            <button
              id="first-artifacts"
              onClick={() => q.moreEvidence("artifacts", true).catch(q.failure)}
            >
              First file page
            </button>
            <h2>Where this run came from</h2>
            <div id="lineage" />
          </section>
        </div>
      </section>
    </section>
  );
}
