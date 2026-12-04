import { useEffect, useState } from "react";
import { api } from "./runtime";

type BundleJob = {
  id: string;
  status: "building" | "ready" | "failed";
  stage: string;
  completed: number;
  total: number | null;
  percent: number | null;
  size_bytes: number | null;
  error: string | null;
};

export function AnalysisBundle({ experiment }: { experiment: string }) {
  const [visible, setVisible] = useState(false);
  const [message, setMessage] = useState("");
  const [downloading, setDownloading] = useState(false);
  const [job, setJob] = useState<BundleJob | null>(null);
  const [starting, setStarting] = useState(false);
  const endpoint = `/experiments/${encodeURIComponent(experiment)}/analysis-bundle`;
  const building = starting || job?.status === "building";
  const ready = job?.status === "ready";
  const url = new URL(
    `/api/v1/experiments/${encodeURIComponent(experiment)}/analysis-bundle.zip`,
    location.origin,
  ).href;
  const downloadUrl = ready ? `${url}?job_id=${encodeURIComponent(job.id)}` : url;
  useEffect(() => {
    if (!visible || starting) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const controller = new AbortController();
    async function refresh() {
      try {
        const response = await api<BundleJob | null>(endpoint, { signal: controller.signal });
        if (!active) return;
        setJob(response.data);
        if (response.data?.status === "failed") setMessage(response.data.error || "Preparation failed.");
      } catch (error) {
        if (active) setMessage(error instanceof Error ? error.message : "Could not check bundle progress.");
      } finally {
        if (active) timer = setTimeout(refresh, 2000);
      }
    }
    void refresh();
    return () => { active = false; controller.abort(); clearTimeout(timer); };
  }, [visible, endpoint, starting]);
  async function build() {
    setStarting(true);
    setJob(null);
    setMessage("");
    try {
      const response = await api<BundleJob>(endpoint, { method: "POST" });
      setJob(response.data);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not start bundle preparation.");
    } finally {
      setStarting(false);
    }
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(downloadUrl);
      setMessage("Link copied.");
    } catch {
      setMessage("Select and copy the link below.");
    }
  }
  async function download() {
    if (!ready) return;
    setDownloading(true);
    setMessage("Receiving the prepared bundle…");
    try {
      const response = await fetch(downloadUrl);
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.error?.message || `Download failed (${response.status}). Please retry.`);
      }
      setMessage("Receiving the analysis bundle…");
      const blob = await response.blob();
      const link = document.createElement("a");
      const objectUrl = URL.createObjectURL(blob);
      link.href = objectUrl;
      link.download = `quorum-analysis-${experiment}.zip`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
      setMessage("Bundle ready. Check your browser’s downloads.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Download failed. Please retry.");
    } finally {
      setDownloading(false);
    }
  }
  return (
    <section className="analysis-bundle" aria-label="AI analysis bundle">
      <button onClick={() => setVisible(!visible)} aria-expanded={visible}>
        Share with an AI
      </button>
      {visible && (
        <div>
          <p>
            Download recorded runs, configurations, information spaces, and evidence
            with a README and AI analysis instructions. Anyone with network access
            to this URL can download it without signing in, including private agent
            evidence. Local network links require access to this server.
          </p>
          <label>
            Agent download URL
            <input readOnly value={downloadUrl} onFocus={(event) => event.target.select()} />
          </label>
          <button onClick={copy}>Copy download link</button>{" "}
          <button onClick={build} disabled={building || downloading}>
            {building ? "Building bundle…" : "Build bundle"}
          </button>{" "}
          <button onClick={download} disabled={!ready || downloading || starting}>
            {downloading ? "Downloading…" : "Download bundle"}
          </button>
          {building && <div aria-live="polite">
            <p>{job?.stage || "Starting preparation"}
              {job?.total ? ` — ${job.completed} of ${job.total} runs (${job.percent}%)` :
                job?.completed ? ` — ${job.completed.toLocaleString()} records written` : "…"}
            </p>
            <progress aria-label="Bundle preparation progress" max={100} value={job?.percent ?? undefined} />
            <p>The server is assembling the ZIP. Download becomes available when it is complete.</p>
          </div>}
          {ready && <p>Bundle ready · {((job.size_bytes || 0) / 1_000_000).toFixed(1)} MB.
            Prepared downloads are temporary; rebuild if one expires.</p>}
          {!job && !starting && <p>Build the bundle first, then download the completed ZIP.</p>}
          <p role="status">{message}</p>
        </div>
      )}
    </section>
  );
}
