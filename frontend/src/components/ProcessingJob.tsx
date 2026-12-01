import { useState } from "react";
import type { Job } from "../types/workspace";
import { changeJob } from "../services/api";

export function ProcessingJob({
  job,
  refresh,
}: {
  job: Job;
  refresh: () => Promise<void>;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const active = job.state === "queued" || job.state === "processing";
  const retry =
    ["failed", "cancelled", "interrupted"].includes(job.state) &&
    job.attempts < job.max_attempts;
  async function change() {
    setBusy(true);
    setError("");
    try {
      await changeJob(job.id, active ? "cancel" : "retry");
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="job-status">
      <div>
        <strong>Transcription</strong>
        <span role="status">
          {job.state} · {job.progress}%
        </span>
      </div>
      <progress
        aria-label="Transcription progress"
        max={100}
        value={job.progress}
      />
      {job.error && <p>{job.error}</p>}
      {error && <p role="alert">{error}</p>}
      {(active || retry) && (
        <button
          type="button"
          className="secondary"
          disabled={busy}
          onClick={() => void change()}
        >
          {active ? "Cancel job" : "Retry transcription"}
        </button>
      )}
    </div>
  );
}
