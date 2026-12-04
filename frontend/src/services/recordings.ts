import type { Job } from "../types/workspace";
import { request } from "./api";

export async function recordingChoices<T extends { id: number; title: string }>() {
  const rows: T[] = [];
  for (let offset = 0; ; offset += 200) {
    const page = await request<T[]>("/catalog?limit=200&offset=" + offset);
    rows.push(...page);
    if (page.length < 200) return rows;
  }
}

export interface Options {
  provider: "local" | "cloud" | "automatic";
  language: "auto" | "en" | "hi" | "hinglish";
  model: "tiny" | "base" | "small";
  device: "auto" | "cpu" | "cuda";
  cloud_consent: boolean;
}
export const defaults: Options = {
  provider: "local",
  language: "auto",
  model: "base",
  device: "auto",
  cloud_consent: false,
};
export interface Segment {
  id: number;
  start_ms: number;
  end_ms: number;
  text: string;
  speaker: string | null;
  words: { start_ms: number; end_ms: number; text: string }[];
}
export interface Transcript {
  speaker_activity?: {speaking_ms:Record<string,number>; intervals:Record<string,[number,number][]>};
  text: string;
  provider: string;
  model: string;
  language: string | null;
  duration_ms: number;
  processing_seconds: number;
  device: string | null;
  compute_type: string | null;
  revision: number;
  status: string;
  warnings: string[];
  fallback_reason: string | null;
  segments: Segment[];
}
export interface Recording {
  id: number;
  title: string;
  duration_ms: number | null;
  size_bytes: number | null;
  metadata: { mode?: string; audio_codec?: string; extension?: string };
  playback_available: boolean;
  jobs: Job[];
  transcript: Transcript | null;
}
export function timecode(ms: number) {
  const seconds = Math.floor(ms / 1000);
  return [
    Math.floor(seconds / 3600),
    Math.floor(seconds / 60) % 60,
    seconds % 60,
  ]
    .slice(seconds >= 3600 ? 0 : 1)
    .map((part, i) => (i ? String(part).padStart(2, "0") : String(part)))
    .join(":");
}
export const getRecording = (id: number) =>
  request<Recording>("/recordings/" + id);
export const getJob = (id: number) => request<Job>("/jobs/" + id);
export const startTranscription = (id: number, options: Options) =>
  request<{ id: number }>(`/recordings/${id}/transcriptions`, "POST", options);
export const removeRecording = (id: number) =>
  request<void>("/recordings/" + id, "DELETE");

export function uploadRecording(
  file: File,
  title: string,
  mode: string,
  options: Options,
  progress: (v: number) => void,
  signal: AbortSignal,
) {
  const params = new URLSearchParams({
    title,
    mode,
    extension: file.name.split(".").pop()?.toLowerCase() || "",
  });
  for (const [key, value] of Object.entries(options))
    params.set(key, String(value));
  return new Promise<{ id: number; job_id: number }>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/recordings?" + params);
    xhr.setRequestHeader("X-MeetIntel", "workspace");
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.responseType = "json";
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) progress(Math.round((e.loaded * 100) / e.total));
    };
    xhr.onload = () =>
      xhr.status === 201
        ? resolve(xhr.response)
        : reject(
            new Error(
              typeof xhr.response?.detail === "string"
                ? xhr.response.detail
                : "Check the file format and upload options.",
            ),
          );
    xhr.onerror = () =>
      reject(new Error("The connection to the backend failed."));
    xhr.onabort = () => reject(new Error("Upload cancelled."));
    const abort = () => xhr.abort();
    signal.addEventListener("abort", abort, { once: true });
    xhr.onloadend = () => signal.removeEventListener("abort", abort);
    xhr.send(file);
  });
}
