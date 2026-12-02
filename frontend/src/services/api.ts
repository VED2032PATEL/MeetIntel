import type { Diagnostics, Job, Library, Scope, Workspace } from "../types/workspace";

export async function request<T>(path: string, method = "GET", body?: object, timeoutMs = 8000): Promise<T> {
  const response = await fetch("/api" + path, {
    method,
    headers: method === "GET" ? {} : { "Content-Type": "application/json", "X-MeetIntel": "workspace" },
    body: body && JSON.stringify(body),
    signal: AbortSignal.timeout(timeoutMs),
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => null);
    throw new Error(typeof detail?.detail === "string" ? detail.detail : "The workspace request failed (" + response.status + ").");
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export async function readWorkspace(): Promise<Workspace> {
  const [, diagnostics, jobs, recordings, documents] = await Promise.all([
    request<{status: string}>("/health"), request<Diagnostics>("/diagnostics"),
    request<Job[]>("/jobs"), request<Library>("/library/recordings"), request<Library>("/library/documents"),
  ]);
  return { diagnostics, jobs, recordings, documents };
}

export const runCheck = () => request<{id: number}>("/jobs/database-check", "POST");
export const changeJob = (id: number, action: "cancel" | "retry") => request("/jobs/" + id + "/" + action, "POST");
export const setGrant = (scope: Scope, allowed: boolean) => request("/permissions/" + scope, "PUT", { allowed });
