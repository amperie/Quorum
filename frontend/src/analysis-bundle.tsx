import { useState } from "react";

export function AnalysisBundle({ experiment }: { experiment: string }) {
  const [visible, setVisible] = useState(false);
  const [message, setMessage] = useState("");
  const url = new URL(
    `/api/v1/experiments/${encodeURIComponent(experiment)}/analysis-bundle.zip`,
    location.origin,
  ).href;
  async function copy() {
    try {
      await navigator.clipboard.writeText(url);
      setMessage("Link copied.");
    } catch {
      setMessage("Select and copy the link below.");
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
            <input readOnly value={url} onFocus={(event) => event.target.select()} />
          </label>
          <button onClick={copy}>Copy download link</button>{" "}
          <a href={url} download>Download analysis ZIP</a>
          <p role="status">{message}</p>
        </div>
      )}
    </section>
  );
}
