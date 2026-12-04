import { useState, useEffect } from "react";
import { request } from "../services/api";
type Row = {
  provider: string;
  model: string;
  service: string;
  attempts: number;
  successes: number;
  quota_errors: number;
  audio_minutes: number;
  sent_minutes: number | null;
  latency_seconds: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
};
export function UsageDashboard() {
  const [data, set] = useState<{
      models: Row[];
      fallbacks: Record<string, number>;
    } | null>(null),
    [error, fail] = useState("");
  async function read() {
    try {
      set(await request("/product/usage"));
      fail("");
    } catch (e) {
      fail((e as Error).message);
    }
  }
  useEffect(() => {
    void read();
  }, []);
  return (
    <>
      <header className="page-head">
        <div>
          <h1>Provider usage</h1>
          <p>
            Activity recorded on this device. Google manages official project
            quotas and billing.
          </p>
        </div>
        <button onClick={read}>Refresh counters</button>
      </header>
      {error && <p role="alert">{error}</p>}
      <section className="panel media-form">
        <h2>Model activity</h2>
        {!data && !error && <p>Loading usage…</p>}
        {data && !data.models.length && (
          <p>No provider requests recorded yet.</p>
        )}
        {data?.models.map((r) => (
          <article
            key={r.provider + r.model + r.service}
            className="study-item"
          >
            <h3>{r.model}</h3>
            <small>
              {r.provider} · {r.service}
            </small>
            <dl className="details">
              {Object.entries({
                Attempts: r.attempts,
                Successes: r.successes,
                "Quota errors": r.quota_errors,
                ...(r.service === "batch" || r.service === "live"
                  ? {
                      "Reserved audio minutes": r.audio_minutes.toFixed(2),
                      [r.service === "batch" ? "Successful upload minutes" : "Measured streamed minutes"]:
                        r.sent_minutes?.toFixed(2) ?? "Unreported",
                    }
                  : {}),
                "Input tokens": r.input_tokens ?? "Unreported",
                "Output tokens": r.output_tokens ?? "Unreported",
                "Measured request time": r.latency_seconds === null ? "Unreported" : r.latency_seconds.toFixed(2) + " s",
              }).map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>{v}</dd>
                </div>
              ))}
            </dl>
          </article>
        ))}
      </section>
      {data && (
        <section className="panel media-form">
          <h2>Recorded fallbacks</h2>
          <dl className="details">
            {Object.entries(data.fallbacks).map(([k, v]) => (
              <div key={k}>
                <dt>{k.replaceAll("_", " ")}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}
    </>
  );
}
