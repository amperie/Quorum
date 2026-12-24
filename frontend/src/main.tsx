import { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, initialize, post, q, panels } from "./runtime";
import { parsePage, screenOf } from "./navigation";
import { Status, Tabs, useResource } from "./components";
import { Experiments, Runs, Conditions } from "./discovery";
import { Comparison, Results, RunScreen } from "./analysis";
import { Cleanup, DeleteDialog } from "./actions";
import { AnalysisBundle } from "./analysis-bundle";
import type { DeleteSelection } from "./actions";
import type { Navigation, PageState, RecordData } from "./types";
import "./evidence.css";
import "./workspace.css";

function ExperimentScreen({
  page,
  navigate,
  remove,
  revision,
}: {
  page: PageState;
  navigate: (page: PageState) => void;
  remove: (s: DeleteSelection) => void;
  revision: number;
}) {
  const resource = useResource(
    (signal) =>
      api<Navigation>(`/experiments/${page.experiment}/navigation`, {
        signal,
      }).then((r) => r.data),
    [page.experiment, revision],
  );
  const tab = ["Results", "Runs", "Conditions"].includes(
    page.experimentTab || "",
  )
    ? page.experimentTab!
    : "Results";
  const data = resource.data;
  return (
    <>
      <nav id="breadcrumbs" aria-label="Breadcrumb">
        <button onClick={() => navigate({ screen: "experiments" })}>
          Experiments
        </button>
        <span>/</span>
        <span aria-current="page">{data?.experiment.name || "Experiment"}</span>
        {page.arm && (
          <>
            <span>/</span>
            <span>
              {data?.arms.find((a) => a.key === page.arm)?.label || page.arm}
            </span>
          </>
        )}
      </nav>
      <div className="page-heading">
        <div>
          <span className="eyebrow">EXPERIMENT</span>
          <h1 id="workspace-title" tabIndex={-1}>
            {data?.experiment.name || "Experiment workspace"}
          </h1>
          <p id="scope-label">
            {data?.experiment.description ||
              "Compare conditions, browse executions, and inspect recorded evidence."}
          </p>
        </div>
        {data && (
          <button
            className="quiet"
            onClick={() =>
              remove({ kind: "experiments", items: [data.experiment] })
            }
          >
            Delete this experiment
          </button>
        )}
      </div>
      {data && <AnalysisBundle key={page.experiment} experiment={page.experiment!} />}
      <Tabs
        labels={["Results", "Runs", "Conditions"]}
        value={tab}
        label="Experiment views"
        onChange={(experimentTab) =>
          navigate({
            ...q.state.page,
            experimentTab,
            run: null,
            comparison: null,
          })
        }
      />
      {tab === "Runs" ? (
        <>
          <div className="scope-banner">
            {page.arm ? (
              <>
                Showing arm:{" "}
                <strong>
                  {data?.arms.find((a) => a.key === page.arm)?.label ||
                    page.arm}
                </strong>{" "}
                <button
                  onClick={() => navigate({ ...page, arm: "", filters: {} })}
                >
                  Show all runs in this experiment
                </button>
              </>
            ) : (
              "All arms in this experiment. Select runs to compare their recorded evidence."
            )}
          </div>
          <Runs
            page={page}
            navigate={navigate}
            remove={remove}
            revision={revision}
          />
        </>
      ) : tab === "Results" ? (
        <Results key={page.experiment! + revision} id={page.experiment!} />
      ) : (
        <Status loading={resource.loading} error={resource.error}>
          {data && <Conditions data={data} page={page} navigate={navigate} />}
        </Status>
      )}
    </>
  );
}

let showNotice = (message: string) => {};
initialize((message) => showNotice(message));

function App() {
  const [page, setPage] = useState<PageState>(() => parsePage(location.hash));
  const [connected, setConnected] = useState(false),
    [starting, setStarting] = useState(true),
    [token, setToken] = useState(""),
    [loginError, setLoginError] = useState(""),
    [message, setMessage] = useState(""),
    [revision, setRevision] = useState(0),
    [deletion, setDeletion] = useState<DeleteSelection>(),
    [receipt, setReceipt] = useState<RecordData>();
  showNotice = setMessage;
  const navigate = useCallback((next: PageState) => {
    if (
      (q.state.page?.run || q.state.page?.comparison) &&
      !next.run &&
      !next.comparison
    )
      q.pendingScroll = Number(next.listScroll) || 0;
    ++q.state.detailEpoch;
    ++q.state.listEpoch;
    q.state.view = null;
    q.state.active = next.run || null;
    q.state.experiment = next.experiment || "";
    q.state.arm = next.arm || "";
    q.state.page = next;
    history.pushState(
      null,
      "",
      location.pathname +
        location.search +
        "#" +
        encodeURIComponent(JSON.stringify(next)),
    );
    setPage(next);
    setRevision((r) => r + 1);
    setMessage("");
    window.scrollTo({ top: 0 });
  }, []);
  q.openRun = async (id: string, view?: unknown, event?: any) => {
    if (document.getElementById("run-browser"))
      q.savePage({ listScroll: window.scrollY });
    q.pendingRun = { id, view, event };
    navigate({
      ...q.state.page,
      run: id,
      comparison: null,
      tab: event ? 1 : 0,
      event: event ? { run: event.source_run_id || id, id: event.id } : null,
    });
  };
  q.state.page = { ...page, ...q.state.page };
  q.state.experiment = page.experiment || "";
  Object.assign(window, {
    openExperiment: async (id: string, arm = "") =>
      navigate({
        experiment: id,
        arm,
        experimentTab: arm ? "Runs" : "Results",
      }),
    compareRuns: async (ids: string[]) =>
      navigate({ ...q.state.page, run: null, comparison: ids }),
    ...Object.fromEntries(
      Object.entries(panels).filter(([key]) => key.startsWith("mount")),
    ),
  });
  // Renderer links use the navigation owner, never mount another screen in place.
  q.compareRuns = (ids: string[]) =>
    navigate({ ...q.state.page, run: null, comparison: ids });
  Object.assign(window, { compareBranchRuns: q.compareRuns });
  async function connect(signIn = false) {
    setStarting(true);
    setLoginError("");
    try {
      if (signIn) {
        q.state.token = token;
        await post("/session", {});
        q.state.token = "";
        setToken("");
      }
      q.state.context = (
        await api("/context", { signal: AbortSignal.timeout(30000) })
      ).data;
      q.state.page = page;
      setConnected(true);
    } catch (e) {
      q.state.token = "";
      setConnected(false);
      if ((e as { status?: number }).status !== 401 || signIn)
        setLoginError((e as Error).message);
    } finally {
      setStarting(false);
    }
  }
  useEffect(() => {
    void connect();
    const restore = () => {
      const next = parsePage(location.hash);
      ++q.state.detailEpoch;
      ++q.state.listEpoch;
      q.state.page = next;
      q.state.view = null;
      q.pendingScroll = Number(next.listScroll) || 0;
      setPage(next);
      setRevision((r) => r + 1);
      setMessage("");
    };
    const expired = () => {
      setConnected(false);
      setStarting(false);
    };
    window.addEventListener("popstate", restore);
    window.addEventListener("quorum:unauthorized", expired);
    return () => {
      window.removeEventListener("popstate", restore);
      window.removeEventListener("quorum:unauthorized", expired);
    };
  }, []);
  const screen = screenOf(page);
  const previousScreen = useRef(screen);
  useEffect(() => {
    const prior = previousScreen.current;
    previousScreen.current = screen;
    if ((prior === "run" || prior === "comparison") &&
        (screen === "runs" || screen === "experiment" || screen === "experiments")) {
      document.getElementById("workspace-title")?.focus({preventScroll:true});
    }
  },[screen]);
  const props = { page, navigate, remove: setDeletion, revision };
  if (starting)
    return (
      <div id="startup" className="login-wrap" role="status">
        <div className="login-card">
          <span className="brand">Q / QUORUM</span>
          <h1>Opening your workspace</h1>
          <p>Connecting to the recorded experiment store…</p>
        </div>
      </div>
    );
  if (!connected)
    return (
      <div id="login" className="login-wrap">
        <form
          id="login-form"
          className="login-card"
          onSubmit={(e) => {
            e.preventDefault();
            void connect(true);
          }}
        >
          <span className="brand">Q / QUORUM</span>
          <h1>Open your workspace</h1>
          <p>Understand experiments. Compare conditions. Inspect evidence.</p>
          <label htmlFor="token">Explorer access token</label>
          <input
            id="token"
            type="password"
            required
            autoComplete="off"
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
          <button className="primary">Connect to workspace</button>
          <p id="login-error" role="alert">
            {loginError}
          </p>
        </form>
      </div>
    );
  return (
    <div id="workspace">
      <a
        className="skip-link"
        href="#workspace-main"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById("workspace-main")?.focus();
        }}
      >
        Skip to workspace
      </a>
      <header className="app-header">
        <button
          className="brand"
          onClick={() => navigate({ screen: "experiments" })}
        >
          <span className="mark">Q</span>QUORUM
        </button>
        <nav aria-label="Workspace">
          <button
            id="browse-experiments"
            aria-pressed={screen !== "runs"}
            onClick={() => navigate({ screen: "experiments" })}
          >
            Experiments
          </button>
          <button
            id="all-runs"
            aria-pressed={screen === "runs"}
            onClick={() => navigate({ screen: "runs" })}
          >
            All runs
          </button>
        </nav>
        <div className="header-actions">
          <button
            id="refresh"
            onClick={() => {
              ++q.state.detailEpoch;
              setPage({ ...q.state.page });
              setRevision((r) => r + 1);
              setMessage("");
            }}
          >
            Refresh
          </button>
          <button
            id="logout"
            className="quiet"
            onClick={() =>
              api("/session", { method: "DELETE" }).then(() => {
                q.state.token = "";
                setConnected(false);
              }, q.failure)
            }
          >
            Disconnect
          </button>
        </div>
      </header>
      <main id="workspace-main" tabIndex={-1}>
        <div
          id="notice"
          className="notice"
          role="status"
          aria-live="polite"
          hidden={!message}
        >
          {message}
        </div>
        <Cleanup revision={revision} receipt={receipt} />
        {(screen === "experiments" || screen === "runs") && (
          <div className="page-heading">
            <div>
              <span className="eyebrow">EXPERIMENT WORKSPACE</span>
              <h1 id="workspace-title" tabIndex={-1}>
                {screen === "experiments" ? "Experiments" : "All runs"}
              </h1>
              <p id="scope-label">
                {screen === "experiments"
                  ? "Start with the question being studied. Explore its conditions, results, and executions."
                  : "Executions across all experiments. Filter the list, then open a run or select runs to compare."}
              </p>
            </div>
          </div>
        )}
        {screen === "experiments" ? (
          <Experiments key={revision} {...props} />
        ) : screen === "runs" ? (
          <Runs key={"runs" + revision} {...props} />
        ) : screen === "experiment" ? (
          <ExperimentScreen key={page.experiment + ":" + revision} {...props} />
        ) : screen === "run" ? (
          <RunScreen {...props} />
        ) : (
          <Comparison {...props} />
        )}
        <footer>
          <span>Quorum / Recorded evidence</span>
          <details>
            <summary>Connection details</summary>
            <code id="store-id">{q.state.context?.store_id}</code>
          </details>
        </footer>
      </main>
      {deletion && (
        <DeleteDialog
          selection={deletion}
          close={() => setDeletion(undefined)}
          done={(result) => {
            setReceipt(result);
            if (
              deletion.kind === "experiments" &&
              deletion.items.some((item) => item.id === page.experiment)
            )
              navigate({ screen: "experiments" });
            setRevision((r) => r + 1);
            setMessage(
              "Deletion accepted. Removed records no longer appear in the workspace.",
            );
          }}
        />
      )}
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
