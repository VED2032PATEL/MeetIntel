import { useEffect, useRef, useState, type FormEvent } from "react";
import { UploadCloud, AudioLines } from "lucide-react";
import { Link } from "react-router-dom";
import { TranscriptionFields } from "../components/TranscriptionFields";
import { ProcessingJob } from "../components/ProcessingJob";
import { defaults, getJob, uploadRecording } from "../services/recordings";
import type { Job } from "../types/workspace";
import {preferences,providerChoice} from "../services/product";

const extensions = ".mp3,.wav,.m4a,.flac,.ogg,.webm,.mp4,.mkv,.mov";
export function Upload() {
  const [file, setFile] = useState<File | null>(null),
    [title, setTitle] = useState(""),
    [mode, setMode] = useState("general");
  const [options, setOptions] = useState(defaults),
    [percent, setPercent] = useState(0),
    [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<{ id: number; job_id: number } | null>(
      null,
    ),
    [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState(""),
    [drag, setDrag] = useState(false);
  const cancel = useRef<AbortController | null>(null);
  useEffect(()=>{let active=true;preferences().then(p=>{if(active)setOptions({...defaults,provider:providerChoice(p.transcription_provider),model:p.whisper_model,device:p.whisper_device,language:p.speech_language})}).catch(e=>setError(e.message));return()=>{active=false}},[]);
  function choose(f?: File) {
    if (!f) return;
    setFile(f);
    setTitle(f.name.replace(/\.[^.]+$/, ""));
    setError("");
    setSaved(null);
    setJob(null);
    setOptions((v) => ({ ...v, cloud_consent: false }));
  }
  const jobId = saved?.job_id;
  useEffect(() => {
    if (!jobId) return;
    let mounted = true;
    const poll = async () => {
      try {
        const next = await getJob(jobId);
        if (mounted) setJob(next);
      } catch (e) {
        if (mounted) setError((e as Error).message);
      }
    };
    void poll();
    const timer = setInterval(() => void poll(), 1800);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, [jobId]);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setError("");
    setBusy(true);
    setPercent(0);
    cancel.current = new AbortController();
    try {
      setSaved(
        await uploadRecording(
          file,
          title,
          mode,
          options,
          setPercent,
          cancel.current.signal,
        ),
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Upload recording</h1>
          <p>Import lecture, meeting or interview audio and video.</p>
        </div>
      </div>
      <form className="panel media-form" onSubmit={submit}>
        <fieldset disabled={busy}>
          <legend>Recording</legend>
          <label
            className={"drop-zone" + (drag ? " dragging" : "")}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              if (!busy) choose(e.dataTransfer.files[0]);
            }}
          >
            {file ? <AudioLines /> : <UploadCloud />}
            <strong>
              {file ? file.name : "Choose a file or drop it here"}
            </strong>
            <small>MP3, WAV, M4A, FLAC, OGG, WebM, MP4, MKV and MOV</small>
            <input
              aria-label="Recording file"
              type="file"
              accept={extensions}
              onChange={(e) => choose(e.target.files?.[0])}
            />
          </label>
          <div className="fields">
            <label>
              Recording title
              <input
                value={title}
                maxLength={200}
                required
                onChange={(e) => setTitle(e.target.value)}
              />
            </label>
            <label>
              Recording mode
              <select value={mode} onChange={(e) => setMode(e.target.value)}>
                <option value="general">General</option>
                <option value="lecture">Lecture</option>
                <option value="meeting">Meeting</option>
              </select>
            </label>
          </div>
        </fieldset>
        <fieldset disabled={busy}>
          <legend>Transcription</legend>
          <TranscriptionFields value={options} onChange={setOptions} />
        </fieldset>
        {!saved && (
          <button type="submit" className="primary" disabled={busy || !file}>
            {busy ? "Importing…" : "Upload and transcribe"}
          </button>
        )}
        {busy && (
          <div className="job-status">
            <span>
              {percent === 100
                ? "Validating and converting audio…"
                : `Uploading · ${percent}%`}
            </span>
            <progress aria-label="Upload progress" max={100} value={percent} />
            {percent < 100 && (
              <button
                type="button"
                className="link"
                onClick={() => cancel.current?.abort()}
              >
                Cancel upload
              </button>
            )}
          </div>
        )}
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        {saved && (
          <>
            <Link className="panel-link" to={"/recordings/" + saved.id}>
              Open recording
            </Link>
            {job && (
              <ProcessingJob
                job={job}
                refresh={async () => setJob(await getJob(saved.job_id))}
              />
            )}
          </>
        )}
      </form>
    </>
  );
}
