import { useEffect, useState } from "react";
import { preferences, type Prefs } from "../services/product";
import { request } from "../services/api";
type Runtime = {
  gemini_model: string;
  gemini_transcription_model: string;
  gemini_live_model: string;
  ollama_model: string;
  diarization_enabled: boolean;
  ollama_available:boolean;
  whisper: Record<string, boolean>;
  embeddings: boolean;
  concurrent_cloud: number;
  retries: number;
  live_session_minutes: number;
};
const modes = {
  ai_provider: ["offline", "online", "automatic"],
  transcription_provider: ["local", "auto", "gemini"],
  live_transcription_provider: ["local", "auto", "gemini"],
  whisper_model: ["tiny", "base", "small"],
  whisper_live_model: ["tiny", "base"],
  whisper_device: ["auto", "cpu", "cuda"],
  speech_language: ["auto", "en", "hi"],
  output_language: ["English", "Hindi"],
};
const names = {
  ai_provider: "AI operating mode",
  transcription_provider: "Batch transcription default",
  live_transcription_provider: "Live transcription default",
  whisper_model: "Whisper model",
  whisper_live_model: "Live Whisper model",
  whisper_device: "Whisper device",
  speech_language: "Speech language",
  output_language: "Study output language",
};
const limits = {
  gemini_max_requests_per_minute: "Requests per minute",
  gemini_max_requests_per_day: "Requests per day",
  gemini_max_audio_minutes_per_day: "Batch audio minutes per day",
  gemini_max_live_minutes_per_day: "Live audio minutes per day",
};
export function ProductSettings() {
  const [p, set] = useState<Prefs | null>(null),
    [rt, runtime] = useState<Runtime | null>(null),
    [message, info] = useState(""),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  useEffect(() => {
    Promise.all([
      preferences().then(set),
      request<Runtime>("/product/runtime").then(runtime),
    ]).catch((e) => fail(e.message));
  }, []);
  async function run(f: () => Promise<string>) {
    wait(true);
    fail("");
    info("");
    try {
      info(await f());
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <section className="panel media-form">
      <h2>Provider preferences</h2>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {message && <p role="status">{message}</p>}
      {p && rt && (
        <fieldset disabled={busy} className="product-fields">
          <div className="live-fields">
            {(Object.keys(modes) as (keyof typeof modes)[]).map((k) => (
              <label key={k}>
                {names[k]}
                <select
                  value={p[k]}
                  onChange={(e) => set({ ...p, [k]: e.target.value })}
                >
                  {modes[k].map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
              </label>
            ))}
            <label>
              Workspace timezone
              <input
                value={p.app_timezone}
                onChange={(e) => set({ ...p, app_timezone: e.target.value })}
              />
            </label>
          </div>
          <details>
            <summary>Application quota guardrails</summary>
            <div className="live-fields">
              {(Object.keys(limits) as (keyof typeof limits)[]).map((k) => (
                <label key={k}>
                  {limits[k]}
                  <input
                    type="number"
                    min={1}
                    value={p[k] ?? ""}
                    onChange={(e) =>
                      set({
                        ...p,
                        [k]: e.target.value ? Number(e.target.value) : null,
                      })
                    }
                  />
                </label>
              ))}
            </div>
            <p>
              {rt.concurrent_cloud} concurrent cloud jobs · {rt.retries} retries
              · {rt.live_session_minutes} minutes per live session. Empty
              required budgets block cloud execution.
            </p>
          </details>
          <button
            className="primary"
            onClick={() =>
              run(async () => {
                set(await request<Prefs>("/product/preferences", "PUT", p));
                return "Preferences saved.";
              })
            }
          >
            Save preferences
          </button>
          <h3>Configured models</h3>
          <dl className="details">
            {Object.entries({
              "Gemini generation": rt.gemini_model,
              "Gemini transcription": rt.gemini_transcription_model,
              "Gemini live": rt.gemini_live_model,
              Ollama: rt.ollama_model + (rt.ollama_available?" · ready":" · service or model unavailable"),
              Diarization: rt.diarization_enabled ? "Enabled" : "Disabled",
              "Local Whisper weights":
                Object.entries(rt.whisper)
                  .filter(([, v]) => v)
                  .map(([k]) => k)
                  .join(", ") || "None cached",
              "Multilingual embeddings": rt.embeddings
                ? "Available"
                : "Not installed",
            }).map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
          <p>
            Gemini connection testing contacts Google and consumes request
            quota. Model identifiers and cloud eligibility are configured on the
            backend.
          </p>
          <div className="actions">
            {["ollama", "gemini"].map((v) => (
              <button
                key={v}
                onClick={() =>
                  run(async () => {
                    const r = await request<{
                      model: string;
                      available: boolean;
                    }>("/study/providers/" + v + "/test", "POST");
                    return (
                      r.model + (r.available ? " available." : " unavailable.")
                    );
                  })
                }
              >
                Test {v} connection
              </button>
            ))}
            <button
              onClick={() =>
                run(async () => {
                  const r = await request<{ bytes: number; skipped: number }>(
                    "/product/storage",
                  );
                  return (
                    "Local data directory: " +
                    (r.bytes / 1048576).toFixed(1) +
                    " MiB" +
                    (r.skipped
                      ? " · " + r.skipped + " inaccessible entries"
                      : "")
                  );
                })
              }
            >
              Measure storage usage
            </button>
          </div>
        </fieldset>
      )}
    </section>
  );
}
