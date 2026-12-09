import { useEffect, useRef, useState } from "react";
import { api, post, q } from "./runtime";
import type { RecordData } from "./types";

export interface DeleteSelection {
  kind: "runs" | "experiments";
  items: { id: string; name: string }[];
}
export function DeleteDialog({
  selection,
  close,
  done,
}: {
  selection: DeleteSelection;
  close: () => void;
  done: (receipt: RecordData) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [plan, setPlan] = useState<RecordData>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const body = {
    [selection.kind === "runs" ? "run_ids" : "experiment_ids"]:
      selection.items.map((i) => i.id),
  };
  async function preview() {
    setBusy(true);
    setError("");
    try {
      setPlan((await post("/" + selection.kind + "/delete", body)).data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    let active = true;
    ref.current?.showModal();
    if (selection.items.length > 100)
      setError("Select at most 100 records per deletion.");
    else
      post("/" + selection.kind + "/delete", body).then(
        (r) => {
          if (active) setPlan(r.data);
        },
        (e) => {
          if (active) setError(e.message);
        },
      );
    return () => {
      active = false;
    };
  }, [selection]);
  async function remove() {
    setBusy(true);
    setError("");
    try {
      const result = await post("/" + selection.kind + "/delete", {
        ...body,
        fingerprint: plan!.fingerprint,
      });
      done(result.data);
      close();
    } catch (e) {
      setError((e as Error).message);
      setPlan(undefined);
    } finally {
      setBusy(false);
    }
  }
  const experiments = selection.kind === "experiments";
  return (
    <dialog
      ref={ref}
      id={experiments ? "experiment-delete-dialog" : "delete-dialog"}
      aria-labelledby="delete-title"
      onCancel={(e) => {
        if (busy) e.preventDefault();
        else close();
      }}
    >
      <h2 id="delete-title">Delete {selection.kind} permanently?</h2>
      <p>
        {experiments
          ? "Deletes the selected experiments, all their runs, and owned evidence."
          : "Deletes selected runs and owned evidence. Experiments are retained."}{" "}
        This cannot be undone.
      </p>
      <ul id="delete-run-list">
        {selection.items.map((i) => (
          <li key={i.id}>{i.name || i.id}</li>
        ))}
      </ul>
      <p id="delete-summary" role="status">
        {error ||
          (!plan
            ? "Checking dependencies…"
            : plan.blockers?.length
              ? "Deletion blocked: " + plan.blockers.join(", ")
              : `${selection.items.length} ${experiments ? "experiment(s), " + plan.run_count + " run(s)" : "run(s)"} · ${plan.artifact_count} owned artifacts. Ready to delete.`)}
      </p>
      <div className="header-actions">
        {error && <button disabled={busy} onClick={preview}>Refresh deletion preview</button>}
        <button id="delete-cancel" disabled={busy} onClick={close}>
          Cancel
        </button>
        <button
          id="delete-confirm"
          className="danger"
          disabled={busy || !plan || !!plan.blockers?.length}
          onClick={remove}
        >
          {busy
            ? "Deleting…"
            : experiments
              ? "Delete experiments permanently"
              : "Delete permanently"}
        </button>
      </div>
    </dialog>
  );
}

export function Cleanup({
  revision,
  receipt,
}: {
  revision: number;
  receipt?: RecordData;
}) {
  const [jobs, setJobs] = useState<RecordData[]>([]);
  const [error, setError] = useState("");
  const tracked = useRef(new Map<string, RecordData>());
  useEffect(() => {
    if (receipt) tracked.current.set(receipt.operation_id, receipt);
    let stopped = false,
      timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const result = await api<RecordData[]>("/deletions");
        if (stopped) return;
        const pending = new Set(result.data.map((job) => job.operation_id));
        for (const job of result.data)
          tracked.current.set(job.operation_id, job);
        for (const [id, job] of tracked.current)
          if (!pending.has(id) && job.state !== "succeeded") {
            const completed = await api<RecordData[]>(`/deletions/${id}`);
            if (stopped) return;
            tracked.current.set(id, completed.data[0]);
          }
        setJobs([...tracked.current.values()]);
        setError("");
        if (
          [...tracked.current.values()].some((job) => job.state !== "succeeded")
        )
          timer = setTimeout(poll, 2000);
      } catch (e) {
        if (!stopped) {
          setError((e as Error).message);
          timer = setTimeout(poll, 5000);
        }
      }
    }
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [revision, receipt]);
  if (!jobs.length && !error) return null;
  return (
    <aside
      id="deletion-progress"
      className="notice"
      aria-label="Deletion progress"
    >
      {error ? (
        <p>Cleanup status unavailable: {error}</p>
      ) : (
        jobs.map((job) => (
          <div key={job.operation_id}>
            <p role="status">
              {job.state === "succeeded"
                ? "Deletion complete."
                : job.phase === "database"
                  ? `Removed from workspace. Deleting database records: ${job.database_batches ?? 0} batches completed.`
                : job.phase === "prefix"
                  ? "Removing remaining files in the experiment folder�"
                : `Removed from workspace. Cleaning stored objects: ${job.completed_objects} of ${job.total_objects}.`}
            </p>
            {job.state === "succeeded" ? (
              <button
                onClick={() => {
                  tracked.current.delete(job.operation_id);
                  setJobs([...tracked.current.values()]);
                }}
              >
                Dismiss
              </button>
            ) : (
              <progress
                max={Math.max(1, job.total_objects)}
                value={job.phase === "database" || job.phase === "prefix" ? undefined : job.completed_objects}
                aria-label={job.phase === "database" ? "Database cleanup in progress" : job.phase === "prefix" ? "Experiment folder cleanup in progress" : "Stored objects removed"}
              />
            )}
            {job.retrying_objects > 0 && (
              <p>
                Automatic retry pending; cleanup resumes after a server restart.
              </p>
            )}
          </div>
        ))
      )}
    </aside>
  );
}
