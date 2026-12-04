import { TranscriptEditor } from "../components/TranscriptEditor";
import {SourceWorkspace} from "../components/SourceWorkspace";
import {preferences,providerChoice} from "../services/product";
import { Attached } from "./Documents";
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams,useSearchParams } from "react-router-dom";
import {
  defaults,
  getRecording,
  removeRecording,
  startTranscription,
  timecode,
  type Recording,
} from "../services/recordings";
import { TranscriptionFields } from "../components/TranscriptionFields";
import { ProcessingJob } from "../components/ProcessingJob";

export function RecordingDetail() {
  const id = Number(useParams().id),
    go = useNavigate(),
    player = useRef<HTMLAudioElement>(null);
  const [params]=useSearchParams();
  const offset=params.get("ms");
  const jump=useCallback(()=>{const ms=Number(offset);if(offset!==null&&Number.isFinite(ms)&&ms>=0&&player.current?.readyState)player.current.currentTime=ms/1000},[offset]);
  useEffect(jump,[jump]);
  const [row, setRow] = useState<Recording | null>(null),
    [error, setError] = useState(""),
    [options, setOptions] = useState(defaults);
  useEffect(()=>{let active=true;preferences().then(p=>{if(active)setOptions({...defaults,provider:providerChoice(p.transcription_provider),device:p.whisper_device,model:p.whisper_model,language:p.speech_language})}).catch(e=>active&&setError(e.message));return()=>{active=false}},[]);
  const [now, setNow] = useState(0),
    [busy, setBusy] = useState(false);
  const refresh = useCallback(async () => {
    try {
      setRow(await getRecording(id));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id]);
  const job = row?.jobs[0];
  const active = job?.state === "queued" || job?.state === "processing";
  useEffect(() => {
    setRow(null);
    void refresh();
  }, [refresh]);
  useEffect(() => {
    if (active) {
      const timer = setInterval(() => void refresh(), 1500);
      return () => clearInterval(timer);
    }
  }, [active, refresh]);
  async function run(task: () => Promise<unknown>) {
    setError("");
    setBusy(true);
    try {
      await task();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!row) return <p role="status">{error || "Loading recording…"}</p>;
  const tr = row.transcript;
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{row.title}</h1>
          <p>
            {row.metadata.mode || "Recording"} ·{" "}
            {row.duration_ms
              ? timecode(row.duration_ms)
              : "Duration unavailable"}{" "}
            · {row.metadata.audio_codec}
          </p>
        </div>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <section className="panel media-form recording-player">
        <h2>Playback</h2>
        {row.playback_available ? (
          <audio
            ref={player}
            controls
            preload="metadata"
            onLoadedMetadata={jump}
            src={`/api/recordings/${id}/playback`}
            onTimeUpdate={() =>
              setNow((player.current?.currentTime || 0) * 1000)
            }
          />
        ) : (
          <p>Playback unavailable.</p>
        )}
        {row.playback_available && (
          <div className="actions">
            <button
              onClick={() => {
                if (player.current)
                  player.current.currentTime = Math.max(
                    0,
                    player.current.currentTime - 10,
                  );
              }}
            >
              Back 10 s
            </button>
            <button
              onClick={() => {
                if (player.current)
                  player.current.currentTime = Math.min(
                    player.current.duration,
                    player.current.currentTime + 10,
                  );
              }}
            >
              Forward 10 s
            </button>
            <label>
              Playback speed{" "}
              <select
                defaultValue="1"
                onChange={(e) => {
                  if (player.current)
                    player.current.playbackRate = Number(e.target.value);
                }}
              >
                {[0.5, 0.75, 1, 1.25, 1.5, 2].map((n) => (
                  <option key={n} value={n}>
                    {n}×
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}
      </section>
      {job && <ProcessingJob job={job} refresh={refresh} />}
      <SourceWorkspace key={id} kind="recording" id={id} title={row.title} hasTranscript={!!tr}/>
      <section className="panel media-form">
        <Attached id={id}/>
        <h2>Transcript{tr && " · revision " + tr.revision}</h2>
        {tr ? (
          <>
            <dl className="details">
              {Object.entries({
                Provider: tr.provider,
                Model: tr.model,
                "Detected language": tr.language || "Unreported",
                "Inference time": tr.processing_seconds.toFixed(1) + " s",
                Device: tr.device || "Cloud",
                "Compute type": tr.compute_type || "Unreported",
                Status: tr.status,
              }).map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>{v}</dd>
                </div>
              ))}
            </dl>
            {tr.fallback_reason && <p>Fallback · {tr.fallback_reason}</p>}
            {tr.warnings.map((w) => (
              <p key={w} className="notice">
                {w}
              </p>
            ))}
            <TranscriptEditor
              id={id}
              tr={tr}
              now={now}
              refresh={refresh}
              seek={(ms) => {
                if (player.current) {
                  player.current.currentTime = ms / 1000;
                  setNow(ms);
                }
              }}
            />
            {!tr.segments.length && <p>No speech segments.</p>}
          </>
        ) : (
          <p>No completed transcript yet.</p>
        )}
      </section>
      {!active && row.playback_available && (
        <details className="panel media-form">
          <summary>Transcription options</summary>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void run(async () => {
                await startTranscription(id, options);
                await refresh();
              });
            }}
          >
            <TranscriptionFields value={options} onChange={setOptions} />
            <button className="primary" disabled={busy}>
              Start transcription
            </button>
          </form>
        </details>
      )}
      <button
        className="remove"
        disabled={busy || active}
        onClick={() => {
          if (
            window.confirm(
              "Delete this recording, its local media and all transcript revisions?",
            )
          )
            void run(async () => {
              await removeRecording(id);
              go("/recordings");
            });
        }}
      >
        Delete recording
      </button>
    </>
  );
}
