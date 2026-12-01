export type Scope = "text" | "audio" | "live_audio" | "documents";
export interface Diagnostics {
  mode: "offline" | "online" | "automatic";
  python: string;
  sqlite: string;
  journal: string;
  revision: string;
  foreign_keys: boolean;
  worker_online: boolean;
  local_slots: number;
  cloud_enabled: boolean;
  free_tier_confirmed: boolean;
  key_configured: boolean;
  permissions: Record<Scope, { enabled: boolean; granted: boolean }>;
  whisper_installed: boolean;
}
export interface Job {
  id: number; kind: string; state: "queued" | "processing" | "completed" | "interrupted" | "cancelled" | "failed";
  progress: number; attempts: number; max_attempts: number; error: string | null; created_at: string;
}
export interface Library {
  total: number;
  items: { id: number; title: string; created_at: string; favourite: boolean }[];
}
export interface Workspace {
  diagnostics: Diagnostics; jobs: Job[]; recordings: Library; documents: Library;
}
