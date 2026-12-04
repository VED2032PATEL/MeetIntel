import { request } from "./api";
export interface Ref {
  title: string;
  available?: boolean;
  document_id?: number;
  recording_id?: number;
  document_revision_id?: number;
  revision_id?: number;
  revision_number?: number;
  start_ms?: number;
  page_number?: number;
  page_kind?: string;
}
export function sourceUrl(r: Ref) {
  return r.document_id
    ? "/documents?d=" +
        r.document_id +
        "&r=" +
        (r.document_revision_id ?? r.revision_id) +
        "&p=" +
        r.page_number
    : "/recordings/" +
        r.recording_id +
        "?ms=" +
        (r.start_ms ?? 0) +
        "&rev=" +
        (r.revision_number ?? "");
}
export function sourceName(r: Ref) {
  return (
    r.title +
    " · " +
    (r.document_id
      ? (r.page_kind || "page") + " " + r.page_number
      : ((r.start_ms ?? 0) / 1000).toFixed(1) + " s")
  );
}
export interface Card {
  id: number;
  front: string;
  back: string;
  explanation: string;
  tags: string[];
  sources: Ref[];
  ready: boolean;
  review_count: number;
  history: { outcome: string; at: string; due: string }[];
  due: string | null;
}
export interface Deck {
  id: number;
  name: string;
  tags: string[];
  cards: Card[];
}
export interface Task {
  id: number;
  title: string;
  description: string;
  owner: string;
  original_date: string;
  due_day: string | null;
  clock: string | null;
  timezone: string;
  date_confirmed: boolean;
  priority: string;
  status: string;
  completed: boolean;
  sources: Ref[];
  timing: string;
}
export interface Prefs {
  ai_provider: "offline" | "online" | "automatic";
  transcription_provider: "local" | "gemini" | "auto";
  live_transcription_provider: "local" | "gemini" | "auto";
  whisper_model: "tiny" | "base" | "small";
  whisper_live_model: "tiny" | "base";
  whisper_device: "auto" | "cpu" | "cuda";
  app_timezone: string;
  speech_language: "auto" | "en" | "hi";
  output_language: "English" | "Hindi";
  gemini_max_requests_per_minute: number | null;
  gemini_max_requests_per_day: number | null;
  gemini_max_audio_minutes_per_day: number | null;
  gemini_max_live_minutes_per_day: number | null;
}
export const preferences = () => request<Prefs>("/product/preferences");
export const providerChoice = (v: Prefs["transcription_provider"]) =>
  v === "gemini" ? "cloud" : v === "auto" ? "automatic" : "local";
export const tags = (value: string) =>
  value
    .split(",")
    .map((v) => v.trim())
    .filter(Boolean);
export async function download(path: string, body?: object) {
  const response = await fetch("/api" + path, {
    method: body ? "POST" : "GET",
    headers: body
      ? { "Content-Type": "application/json", "X-MeetIntel": "workspace" }
      : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok)
    throw Error(
      (await response.json().catch(() => null))?.detail || "Export failed.",
    );
  const url = URL.createObjectURL(await response.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download =
    response.headers
      .get("content-disposition")
      ?.match(/filename="([^"]+)"/)?.[1] || "meetintel-export";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}
