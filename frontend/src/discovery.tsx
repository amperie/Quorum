import { plannedRounds } from "./decision-axis";
import { runLabel } from "./run-label";
import { useEffect, useState } from "react";
import { api, q, query } from "./runtime";
import { Status, useResource } from "./components";
import type { DeleteSelection } from "./actions";
import type { Experiment, Navigation, PageState, Run } from "./types";

interface Props {
  page: PageState;
  navigate: (page: PageState) => void;
  remove: (selection: DeleteSelection) => void;
  revision: number;
}
export function Experiments({ navigate, remove, revision }: Props) {
  const [items, setItems] = useState<Experiment[]>([]),
    [cursor, setCursor] = useState<string | null>(null),
    [next, setNext] = useState<string | null>(null),
    [selected, setSelected] = useState<string[]>([]),
    [search, setSearch] = useState("");
  const resource = useResource(
    (signal) =>
      api<Experiment[]>(
        "/experiments?" + query({ limit: q.limit(), cursor, descending: true }),
        { signal },
      ),
    [cursor, revision],
  );
  useEffect(() => {
    if (resource.data) {
      setItems((old) =>
        cursor ? [...old, ...resource.data!.data] : resource.data!.data,
      );
      setNext(resource.data.page?.next_cursor || null);
    }
  }, [resource.data]);
  const visible = items.filter((i) =>
    [i.name, i.description, i.scenario]
      .join(" ")
      .toLowerCase()
      .includes(search.toLowerCase()),
  );
  return (
    <section id="navigation" aria-label="Experiment navigation">
      <div className="list-toolbar">
        <label>
          Find a loaded experiment
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Name, purpose or scenario"
          />
        </label>
        <label className="check-label">
          <input
            id="select-all-experiments"
            ref={(el) => {
              if (el)
                el.indeterminate =
                  selected.length > 0 && selected.length < items.length;
            }}
            type="checkbox"
            aria-label="Select all loaded experiments"
            disabled={!items.length || resource.loading}
            checked={!!items.length && selected.length === items.length}
            onChange={(e) =>
              setSelected(e.target.checked ? items.map((i) => i.id) : [])
            }
          />
          Select all loaded
        </label>
        <button
          id="delete-selected-experiments"
          disabled={!selected.length}
          onClick={() =>
            remove({
              kind: "experiments",
              items: items.filter((i) => selected.includes(i.id)),
            })
          }
        >
          Delete selected experiments ({selected.length})
        </button>
      </div>
      <Status
        loading={resource.loading && !items.length}
        error={resource.error}
      >
        <div className="experiment-grid">
          {visible.map((item) => (
            <article key={item.id} className="experiment-card">
              <div className="card-top">
                <span className="eyebrow">{item.scenario}</span>
                <input
                  type="checkbox"
                  data-experiment-id={item.id}
                  aria-label={"Select experiment " + item.name}
                  checked={selected.includes(item.id)}
                  onChange={(e) =>
                    setSelected((old) =>
                      e.target.checked
                        ? [...old, item.id]
                        : old.filter((id) => id !== item.id),
                    )
                  }
                />
              </div>
              <h2>
                <button
                  className="text-link"
                  onClick={() =>
                    navigate({
                      screen: "experiment",
                      experiment: item.id,
                      experimentTab: "Results",
                    })
                  }
                >
                  {item.name}
                </button>
              </h2>
              <p>{item.description || "No description recorded."}</p>
              <button
                className="quiet"
                aria-label={"Delete experiment " + item.name}
                onClick={() => remove({ kind: "experiments", items: [item] })}
              >
                Delete experiment
              </button>
            </article>
          ))}
        </div>
        {!visible.length && (
          <p>
            No recorded experiments. Record an experiment using the CLI, or
            change the search.
          </p>
        )}
        {next && (
          <button
            className="load-more"
            disabled={resource.loading}
            onClick={() => setCursor(next)}
          >
            More experiments
          </button>
        )}
      </Status>
    </section>
  );
}

export function Runs({ page, navigate, remove, revision }: Props) {
  const [filters, setFilters] = useState<Record<string, string>>(
      page.filters || {},
    ),
    [applied, setApplied] = useState<Record<string, string>>(
      page.filters || {},
    ),
    [cursor, setCursor] = useState<string | null>(null),
    [next, setNext] = useState<string | null>(null),
    [items, setItems] = useState<Run[]>([]),
    [selected, setSelected] = useState<string[]>([]),
    [group, setGroup] = useState(page.runGrouping || "none");
  const exact = Object.fromEntries(
    [
      "status",
      "scenario",
      "arm",
      "split",
      "campaign_kind",
      "template_id",
      "config_hash",
    ]
      .map((key) => [key, applied[key] ?? ((key === "arm" && page.arm) || "")])
      .filter(([, v]) => v),
  );
  if (page.experiment) exact.experiment_id = page.experiment;
  const resource = useResource(
    (signal) =>
      api<Run[]>(
        "/runs?" +
          query({
            compact: true,
            filters: exact,
            search: applied.search,
            sort: applied.sort || "created_at",
            descending: !applied.sort || applied.sort === "created_at",
            limit: q.limit(),
            cursor,
          }),
        { signal },
      ),
    [JSON.stringify(applied), page.experiment, page.arm, cursor, revision],
  );
  useEffect(() => {
    if (resource.data) {
      setItems((old) =>
        cursor ? [...old, ...resource.data!.data] : resource.data!.data,
      );
      setNext(resource.data.page?.next_cursor || null);
      if (!cursor) setSelected([]);
    }
  }, [resource.data]);
  useEffect(() => {
    q.state.runs = items;
    q.state.selected = new Set(selected);
    if (items.length && q.pendingScroll) {
      const top = q.pendingScroll;
      q.pendingScroll = 0;
      requestAnimationFrame(() => window.scrollTo({ top }));
    }
  }, [items, selected]);
  const field = (key: string, value: string) =>
    setFilters((old) => ({ ...old, [key]: value }));
  const change = () => {
    setCursor(null);
    setApplied(filters);
    navigate({ ...q.state.page, filters, arm: filters.arm ?? page.arm });
  };
  const groups = new Map<string, Run[]>();
  for (const run of items) {
    const key =
      group === "arm"
        ? run.arm_label || run.arm
        : group === "seed"
          ? `Seed ${run.continuation_seed}`
          : "";
    groups.set(key, [...(groups.get(key) || []), run]);
  }
  return (
    <section id="run-browser">
      <form
        id="filters"
        className="filters"
        onSubmit={(e) => {
          e.preventDefault();
          change();
        }}
      >
        <label>
          Run name
          <input
            id="search"
            type="search"
            value={filters.search || ""}
            placeholder="Search all run names…"
            onChange={(e) => field("search", e.target.value)}
          />
        </label>
        <label>
          Status
          <select
            id="status"
            value={filters.status || ""}
            onChange={(e) => field("status", e.target.value)}
          >
            <option value="">All statuses</option>
            {[
              "completed",
              "running",
              "failed",
              "incomplete",
              "queued",
              "cancelled",
            ].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        <label>
          Scenario
          <input
            id="scenario"
            value={filters.scenario || ""}
            onChange={(e) => field("scenario", e.target.value)}
            placeholder="Exact scenario"
          />
        </label>
        <label>
          Sort
          <select
            id="sort"
            value={filters.sort || "created_at"}
            onChange={(e) => field("sort", e.target.value)}
          >
            <option value="created_at">Newest first</option>
            <option value="name">Name A–Z</option>
            <option value="status">Status</option>
          </select>
        </label>
        <button className="primary">Apply filters</button>
        <details>
          <summary>Additional exact filters</summary>
          <div className="activity-controls">
            {[
              ["arm", "Arm"],
              ["split", "Split"],
              ["campaign_kind", "Campaign kind"],
              ["template_id", "Template ID"],
              ["config_hash", "Configuration hash"],
            ].map(([key, label]) => (
              <label key={key}>
                {label}
                <input
                  id={"filter-" + key}
                  value={filters[key] ?? (key === "arm" ? page.arm || "" : "")}
                  onChange={(e) => field(key, e.target.value)}
                />
              </label>
            ))}
          </div>
        </details>
      </form>
      <div className="list-toolbar">
        <span id="run-count" role="status">
          {resource.loading
            ? "Loading runs…"
            : `${items.length} runs loaded${next ? " · more available" : ""}`}
        </span>
        <label>
          Group runs
          <select
            value={group}
            onChange={(e) => {
              setGroup(e.target.value);
              q.savePage({ runGrouping: e.target.value });
            }}
          >
            <option value="none">No grouping</option>
            <option value="arm">Arm / condition</option>
            <option value="seed">Repetition / seed</option>
          </select>
        </label>
        <div className="header-actions">
          <button
            id="delete-selected"
            disabled={!selected.length}
            onClick={() =>
              remove({
                kind: "runs",
                items: items.filter((i) => selected.includes(i.id)),
              })
            }
          >
            Delete selected
          </button>
          <button
            id="compare"
            disabled={selected.length < 2 || selected.length > 20}
            onClick={() =>
              navigate({ ...q.state.page, run: null, comparison: selected })
            }
          >
            Compare selected <span id="selection-count">{selected.length}</span>
          </button>
        </div>
      </div>
      {resource.error && <p role="alert">{resource.error}</p>}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>
                <input
                  id="select-all-runs"
                  ref={(el) => {
                    if (el)
                      el.indeterminate =
                        selected.length > 0 && selected.length < items.length;
                  }}
                  type="checkbox"
                  aria-label="Select all loaded runs"
                  disabled={!items.length || resource.loading}
                  checked={!!items.length && selected.length === items.length}
                  onChange={(e) =>
                    setSelected(e.target.checked ? items.map((i) => i.id) : [])
                  }
                />
              </th>
              {[
                "Run",
                "Arm / condition",
                ...(!page.experiment ? ["Experiment"] : []),
                "Seed",
                "Status",
                "Planned rounds",
                "Actions",
              ].map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody id="runs">
            {[...groups].flatMap(([label, runs]) => [
              ...(label
                ? [
                    <tr className="group-row" key={"group-" + label}>
                      <th colSpan={page.experiment ? 7 : 8}>
                        {label} · {runs.length} runs
                      </th>
                    </tr>,
                  ]
                : []),
              ...runs.map((run) => (
                <tr key={run.id}>
                  <td>
                    <input
                      type="checkbox"
                      data-run-id={run.id}
                      aria-label={"Select " + (page.experiment || runLabel(run).startsWith(run.experiment_name || "Recorded study") ? "" : (run.experiment_name || "Recorded study") + " · ") + runLabel(run)}
                      checked={selected.includes(run.id)}
                      onChange={(e) =>
                        setSelected((old) =>
                          e.target.checked
                            ? [...old, run.id]
                            : old.filter((id) => id !== run.id),
                        )
                      }
                    />
                  </td>
                  <td>
                    <button
                      data-run-name={runLabel(run)}
                      aria-label={(page.experiment || runLabel(run).startsWith(run.experiment_name || "Recorded study") ? "" : (run.experiment_name || "Recorded study") + " · ") + runLabel(run)}
                      onClick={() => q.openRun(run.id)}
                    >
                      {!page.experiment&&!runLabel(run).startsWith(run.experiment_name || "Recorded study")&&<span className="mobile-run-study">{run.experiment_name || "Recorded study"} · </span>}{runLabel(run)}
                    </button>
                    <span
                      ref={(el) => {
                        if (el) {
                          el.replaceChildren();
                          const badge = q.runEfficiency(run);
                          if (badge) el.append(badge);
                        }
                      }}
                    />
                    <small>{run.description}</small>
                  </td>
                  <td title={run.arm_description}>
                    {run.arm_label || run.arm}
                  </td>
                  {!page.experiment && (
                    <td>
                      <button
                        data-experiment-id={run.experiment_id}
                        onClick={() =>
                          navigate({
                            experiment: run.experiment_id,
                            experimentTab: "Results",
                          })
                        }
                      >
                        {run.experiment_name || "Recorded study"}
                      </button>
                    </td>
                  )}
                  <td>{run.continuation_seed}</td>
                  <td>
                    <span className={"badge " + run.status}>{run.recording_error ? "Recovery required" : run.status}</span>
                  </td>
                  <td>{plannedRounds(run.config_json) ?? "Not recorded"}</td>
                  <td>
                    <button
                      aria-label={"Delete " + runLabel(run)}
                      onClick={() => remove({ kind: "runs", items: [run] })}
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              )),
            ])}
          </tbody>
        </table>
      </div>
      {!items.length && !resource.loading && (
        <div id="empty" className="empty">
          <strong>No matching runs</strong>
          <p>Adjust your filters, or record an experiment using the CLI.</p>
        </div>
      )}
      {next && (
        <button
          id="more-runs"
          className="load-more"
          disabled={resource.loading}
          onClick={() => setCursor(next)}
        >
          Load more runs
        </button>
      )}
    </section>
  );
}

export function Conditions({
  data,
  page,
  navigate,
}: {
  data: Navigation;
  page: PageState;
  navigate: Props["navigate"];
}) {
  const [baseline, setBaseline] = useState(data.arms[0]?.key || ""),
    [treatment, setTreatment] = useState(data.arms[1]?.key || "");
  const repetitions = new Map<string, Run[]>();
  for (const run of data.runs) {
    const key = JSON.stringify([run.episode_id, run.continuation_seed]);
    repetitions.set(key, [...(repetitions.get(key) || []), run]);
  }
  return (
    <section id="navigation" aria-label="Experiment conditions">
      <h2>Arms · conditions being tested</h2>
      <p>
        An arm defines a condition. Each repetition can execute that condition
        as a run. Branch ancestry is shown within run evidence.
      </p>
      <div className="arm-cards">
        {data.arms.map((arm) => (
          <article className="experiment-card" key={arm.key}>
            <h3>{arm.label}</h3>
            <p>{arm.description}</p>
            <button
              onClick={() =>
                navigate({
                  ...page,
                  arm: arm.key,
                  experimentTab: "Runs",
                  filters: {},
                })
              }
            >
              Browse {arm.label} runs
            </button>
          </article>
        ))}
      </div>
      <h2>Runs by repetition and arm</h2>
      <p>
        Choose two different arms to compare runs from the same episode and
        seed. Missing or duplicate cells cannot be paired automatically.
      </p>
      <div className="list-toolbar">
        <label>
          Baseline arm
          <select
            value={baseline}
            onChange={(e) => setBaseline(e.target.value)}
          >
            {data.arms.map((a) => (
              <option key={a.key} value={a.key}>
                {a.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Comparison arm
          <select
            value={treatment}
            onChange={(e) => setTreatment(e.target.value)}
          >
            {data.arms.map((a) => (
              <option key={a.key} value={a.key}>
                {a.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="table-wrap hierarchy-matrix">
        <table>
          <thead>
            <tr>
              <th>Repetition / seed</th>
              {data.arms.map((a) => (
                <th key={a.key}>{a.label}</th>
              ))}
              <th>Compare</th>
            </tr>
          </thead>
          <tbody>
            {[...repetitions].map(([key, runs]) => {
              const a = runs.filter((r) => r.arm === baseline),
                b = runs.filter((r) => r.arm === treatment);
              return (
                <tr key={key}>
                  <th>
                    {runs[0].episode_key} · seed {runs[0].continuation_seed}
                  </th>
                  {data.arms.map((arm) => (
                    <td key={arm.key}>
                      {runs.filter((r) => r.arm === arm.key).length
                        ? runs
                            .filter((r) => r.arm === arm.key)
                            .map((run) => (
                              <div className="hierarchy-run" key={run.id}>
                                <button
                                  onClick={() =>
                                    navigate({
                                      ...page,
                                      run: run.id,
                                      comparison: null,
                                    })
                                  }
                                >
                                  {runs.filter((candidate) => candidate.arm === arm.key).length > 1 && run.name
                                    ? `${run.name} · ${run.id.slice(0, 8)}`
                                    : runLabel(run)}
                                </button>
                                <span className={"badge " + run.status}>
                                  {run.recording_error ? "Recovery required" : run.status}
                                </span>
                                <small>{run.description}</small>
                              </div>
                            ))
                        : "No recorded run"}
                    </td>
                  ))}
                  <td>
                    <button
                      disabled={
                        baseline === treatment ||
                        a.length !== 1 ||
                        b.length !== 1
                      }
                      onClick={() =>
                        navigate({
                          ...page,
                          run: null,
                          comparison: [a[0].id, b[0].id],
                        })
                      }
                    >
                      Compare matching runs
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
