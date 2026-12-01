import { useEffect, useState } from "react";
import { request } from "../services/api";

interface Pending {
  id: number;
  recording_id: number | null;
}
export function ProviderCleanup() {
  const [files, setFiles] = useState<Pending[]>([]),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    request<Pending[]>("/provider-files")
      .then(setFiles)
      .catch(() => setError("Could not check Google file cleanup."));
  }, []);
  async function remove(id: number) {
    setBusy(true);
    setError("");
    try {
      await request("/provider-files/" + id + "/delete", "POST");
      setFiles((list) => list.filter((f) => f.id !== id));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!files.length && !error) return null;
  return (
    <section className="panel media-form">
      <h2>Google file cleanup</h2>
      <p>
        Retry deletion of temporary uploaded files. Google may already have
        processed the audio.
      </p>
      {files.map((f) => (
        <div className="cleanup" key={f.id}>
          <span>
            File {f.id}
            {f.recording_id && " · recording " + f.recording_id}
          </span>
          <button
            type="button"
            className="secondary"
            disabled={busy}
            onClick={() => void remove(f.id)}
          >
            Retry deletion
          </button>
        </div>
      ))}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
