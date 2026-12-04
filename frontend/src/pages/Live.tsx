import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Mic, Radio } from "lucide-react";
import {
  Microphone,
  type LiveOptions,
  type LiveEvent,
} from "../services/microphone";
import { drafts, discard, parts, type Draft } from "../services/drafts";
import { timecode } from "../services/recordings";
import {preferences,providerChoice} from "../services/product";

export function Live() {
  const go = useNavigate(),
    mic = useRef<Microphone | null>(null),
    mounted = useRef(true);
  const [phase, setPhase] = useState("idle"),
    [options, setOptions] = useState<LiveOptions>({
      provider: "local",
      model: "tiny",
      language: null,
      live_consent: false,
      participant_permission: false,
    });
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]),
    [device, setDevice] = useState("");
  const [error, setError] = useState(""),
    [status, setStatus] = useState("Ready"),
    [provider, setProvider] = useState("");
  const [level, setLevel] = useState(0),
    [elapsed, setElapsed] = useState(0),
    [latency, setLatency] = useState<number | null>(null);
  const [captions, setCaptions] = useState<string[]>([]),
    [interim, setInterim] = useState("");
  const [recover, setRecover] = useState<Draft[]>([]),
    [draft, setDraft] = useState<Draft | null>(null);
  const [blob, setBlob] = useState<Blob | null>(null),
    [preview, setPreview] = useState("");
  const [title, setTitle] = useState("Microphone recording"),
    [final, setFinal] = useState("");
  useEffect(()=>{let active=true;preferences().then(p=>{if(active)setOptions(o=>({...o,provider:providerChoice(p.live_transcription_provider),language:p.speech_language==="auto"?null:p.speech_language,model:p.whisper_live_model}))}).catch(()=>{});return()=>{active=false}},[]);
  const startClock = useRef(0),
    accumulated = useRef(0);
  const busy = !["idle", "preview"].includes(phase);
  const enumerate = () =>
    navigator.mediaDevices
      ?.enumerateDevices()
      .then((d) => setDevices(d.filter((v) => v.kind === "audioinput")))
      .catch(() => {});
  const list = () =>
    drafts()
      .then(setRecover)
      .catch(() => setError("Local browser storage is unavailable."));
  useEffect(() => {
    mounted.current = true;
    void list();
    void enumerate();
    return () => {
      mounted.current = false;
      const current = mic.current;
      mic.current = null;
      if (current) void current.stop();
    };
  }, []);
  useEffect(() => {
    if (!blob) {
      setPreview("");
      return;
    }
    const url = URL.createObjectURL(blob);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [blob]);
  useEffect(() => {
    if (phase !== "recording") return;
    const t = setInterval(
      () =>
        setElapsed(
          accumulated.current + performance.now() - startClock.current,
        ),
      150,
    );
    return () => clearInterval(t);
  }, [phase]);
  function event(e: LiveEvent) {
    if (!mounted.current) return;
    if (e.type === "level") {
      setLevel(e.level || 0);
      return;
    }
    if (e.type === "connected") {
      setProvider(e.provider + " · " + e.model);
      setStatus(e.message || "Connected");
    }
    if (e.type === "warning" || e.type === "error") {
      setError(e.message || "Captions interrupted.");
      if (e.type === "error") {
        setStatus("Disconnected");
        setProvider("");
        setInterim("");
      }
    }
    if (e.type === "status") setStatus(e.message || "Capturing");
    if (e.type === "interim") setInterim(e.text || "");
    if (e.type === "final" && e.text) {
      setCaptions((v) => [...v, e.text!]);
      setInterim("");
      setLatency(
        e.captured_ms == null
          ? null
          : Math.max(0, performance.now() - e.captured_ms),
      );
    }
    if (e.type === "end") {
      setStatus("Ended");
      setInterim("");
    }
  }
  async function stop() {
    const current = mic.current;
    if (!current) return;
    mic.current = null;
    setPhase("stopping");
    if (startClock.current)
      accumulated.current += performance.now() - startClock.current;
    setElapsed(accumulated.current);
    setLevel(0);
    try {
      const audio = await current.stop();
      if (!mounted.current) return;
      setBlob(audio);
      setDraft(current.draft);
      setPhase("preview");
      setStatus("Closed");
    } catch {
      setError("Preview unavailable. Reopen the locally saved draft.");
      setPhase("idle");
      void list();
    }
  }
  async function start() {
    setError("");
    setPhase("starting");
    setCaptions([]);
    setInterim("");
    setLatency(null);
    setProvider("");
    setStatus("Connecting");
    let stream: MediaStream | undefined;
    try {
      if (
        !navigator.mediaDevices?.getUserMedia ||
        typeof MediaRecorder === "undefined"
      )
        throw new Error(
          "Use a browser with microphone recording on localhost or HTTPS.",
        );
      stream = await navigator.mediaDevices.getUserMedia({
        audio: device ? { deviceId: { exact: device } } : true,
      });
      if (!mounted.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      const capture = new Microphone(stream, event, () => {
        setError("Microphone disconnected. Recovering available audio.");
        void stop();
      });
      mic.current = capture;
      await capture.start(options);
      if (!mounted.current || mic.current !== capture) return;
      void enumerate();
      accumulated.current = 0;
      startClock.current = performance.now();
      setElapsed(0);
      setPhase("recording");
    } catch (e) {
      stream?.getTracks().forEach((t) => t.stop());
      mic.current = null;
      setError((e as Error).message);
      setPhase("idle");
      setStatus("Closed");
    }
  }
  async function clear() {
    if (draft) await discard(draft.id);
    setDraft(null);
    setBlob(null);
    setPhase("idle");
    await list();
  }
  async function save() {
    if (!draft || !blob) return;
    setPhase("saving");
    setError("");
    const extension = draft.mime.includes("webm")
      ? "webm"
      : draft.mime.includes("ogg")
        ? "ogg"
        : "m4a";
    const params = new URLSearchParams({
      extension,
      title,
      transcribe: String(!!final),
      model: final || "base",
      provider: "local",
    });
    if (draft.session) params.set("capture_id", draft.session);
    try {
      const res = await fetch("/api/recordings?" + params, {
        method: "POST",
        headers: { "X-MeetIntel": "workspace" },
        body: blob,
      });
      if (!res.ok)
        throw new Error((await res.json()).detail || "Could not import audio.");
      const row = await res.json();
      await clear();
      go("/recordings/" + row.id);
    } catch (e) {
      setError((e as Error).message);
      setPhase("preview");
    }
  }
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Live Recording</h1>
          <p>Record a conversation and follow its captions.</p>
        </div>
      </div>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      {phase === "idle" && recover.length > 0 && (
        <section className="panel media-form">
          <h2>Saved browser drafts</h2>
          {recover.map((d) => (
            <div key={d.id}>
              <button
                onClick={async () => {
                  setBlob(new Blob(await parts(d.id), { type: d.mime }));
                  setDraft(d);
                  setPhase("preview");
                }}
              >
                Open {new Date(d.created).toLocaleString()}
              </button>
              <button
                onClick={async () => {
                  if (confirm("Discard this browser draft?")) {
                    await discard(d.id);
                    void list();
                  }
                }}
              >
                Discard
              </button>
            </div>
          ))}
        </section>
      )}
      <section className="panel media-form">
        <div className="live-heading">
          <Mic />
          <h2>Microphone</h2>
          <span role="timer">{timecode(elapsed)}</span>
        </div>
        <fieldset disabled={phase !== "idle"} className="live-fields">
          <label>
            Input device
            <select value={device} onChange={(e) => setDevice(e.target.value)}>
              <option value="">System default</option>
              {devices
                .filter((d) => d.deviceId)
                .map((d, i) => (
                  <option key={d.deviceId} value={d.deviceId}>
                    {d.label || "Microphone " + (i + 1)}
                  </option>
                ))}
            </select>
          </label>
          <label>
            Caption provider
            <select
              value={options.provider}
              onChange={(e) =>
                setOptions({
                  ...options,
                  provider: e.target.value as LiveOptions["provider"],
                  live_consent: false,
                  participant_permission: false,
                })
              }
            >
              <option value="local">Local</option>
              <option value="cloud">Cloud</option>
              <option value="automatic">Automatic</option>
            </select>
          </label>
          <label>
            Local model
            <select
              value={options.model}
              onChange={(e) =>
                setOptions({
                  ...options,
                  model: e.target.value as "tiny" | "base",
                })
              }
            >
              <option>tiny</option>
              <option>base</option>
            </select>
          </label>
          <label>
            Language hint
            <select
              value={options.language || ""}
              onChange={(e) =>
                setOptions({ ...options, language: e.target.value || null })
              }
            >
              <option value="">Automatic</option>
              <option value="en">English</option>
              <option value="hi">Hindi</option>
            </select>
          </label>
          {options.provider !== "local" && (
            <div className="notice wide">
              <p>
                Google receives live microphone audio. On the free tier, Google
                may use input and output to improve its products, including
                through human review. Use non-sensitive audio.
              </p>
              <label>
                <input
                  type="checkbox"
                  checked={options.live_consent}
                  onChange={(e) =>
                    setOptions({ ...options, live_consent: e.target.checked })
                  }
                />{" "}
                I authorize live streaming to Google for this recording.
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={options.participant_permission}
                  onChange={(e) =>
                    setOptions({
                      ...options,
                      participant_permission: e.target.checked,
                    })
                  }
                />{" "}
                I have permission from the participants.
              </label>
            </div>
          )}
        </fieldset>
        <label>
          Audio level <meter min={0} max={1} value={level} />
        </label>
        <div className="actions">
          {phase === "idle" && (
            <button
              className="primary"
              disabled={
                options.provider === "cloud" &&
                !(options.live_consent && options.participant_permission)
              }
              onClick={() => void start()}
            >
              Start recording
            </button>
          )}
          {phase === "recording" && (
            <button
              onClick={() => {
                mic.current?.pause();
                accumulated.current += performance.now() - startClock.current;
                startClock.current = 0;
                setElapsed(accumulated.current);
                setPhase("paused");
                setLevel(0);
              }}
            >
              Pause
            </button>
          )}
          {phase === "paused" && (
            <button
              onClick={() => {
                mic.current?.resume();
                startClock.current = performance.now();
                setPhase("recording");
              }}
            >
              Resume
            </button>
          )}
          {(phase === "recording" || phase === "paused") && (
            <>
              <button className="primary" onClick={() => void stop()}>
                Stop recording
              </button>
              <button
                onClick={async () => {
                  if (confirm("Cancel and discard this recording?")) {
                    const d = mic.current?.draft;
                    await stop();
                    if (d) await discard(d.id);
                    setBlob(null);
                    setDraft(null);
                    setPhase("idle");
                    void list();
                  }
                }}
              >
                Cancel
              </button>
            </>
          )}
        </div>
        <p role="status">
          {phase === "recording"
            ? "Saving audio in this browser"
            : phase === "paused"
              ? "Recording paused"
              : phase === "preview"
                ? "Local preview ready"
                : busy
                  ? phase
                  : "Ready to record"}
        </p>
      </section>
      {blob && (
        <section className="panel media-form">
          <h2>Local preview</h2>
          <audio controls src={preview} />
          <label>
            Recording title
            <input value={title} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <label>
            Final transcription
            <select value={final} onChange={(e) => setFinal(e.target.value)}>
              <option value="">Save audio only</option>
              <option value="base">Local · base</option>
              <option value="small">Local · small</option>
            </select>
          </label>
          <div className="actions">
            <button
              disabled={busy || !title.trim() || !blob.size}
              className="primary"
              onClick={() => void save()}
            >
              Save recording
            </button>
            <button
              disabled={busy}
              onClick={() => {
                if (confirm("Discard this local recording?")) void clear();
              }}
            >
              Discard
            </button>
          </div>
        </section>
      )}
      <section className="panel media-form">
        <div className="live-heading">
          <Radio />
          <h2>Live captions</h2>
        </div>
        <p>
          {status} {provider && " · " + provider}
          {" · "+(phase==="recording"&&provider.toLowerCase().includes("gemini")?"Microphone streaming to Google":options.provider==="local"?"Local captions · audio stays on this device":options.live_consent?"Google streaming authorized for this session":"Cloud streaming requires consent")}
          {latency !== null &&
            " · Caption latency " + (latency / 1000).toFixed(1) + " s"}
        </p>
        {captions.map((v, i) => (
          <p key={i}>{v}</p>
        ))}
        {interim && <p className="interim">Interim · {interim}</p>}
        {!captions.length && !interim && (
          <p>Captions appear here when speech is recognized.</p>
        )}
      </section>
    </>
  );
}
