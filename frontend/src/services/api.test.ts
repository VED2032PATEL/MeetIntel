import { afterEach, expect, it, vi } from "vitest";
import { readWorkspace, runCheck, setGrant } from "./api";

afterEach(() => vi.unstubAllGlobals());

it("uses the same-origin proxy and restricts consent writes to the selected scope", async () => {
  const fetch = vi.fn().mockResolvedValue(new Response('{"granted":true}'));
  vi.stubGlobal("fetch", fetch);
  await setGrant("documents", true);
  expect(fetch).toHaveBeenCalledWith("/api/permissions/documents", expect.objectContaining({
    method: "PUT", body: '{"allowed":true}', headers: expect.objectContaining({ "X-MeetIntel": "workspace" }),
  }));
});

it("surfaces a backend error when scheduling fails", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 503 })));
  await expect(runCheck()).rejects.toThrow("503");
});

it("requires a successful health check for connected state", async () => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) =>
    url.endsWith("/health") ? new Response("", { status: 503 }) : new Response("{}")));
  await expect(readWorkspace()).rejects.toThrow("503");
});
