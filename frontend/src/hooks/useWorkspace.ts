import { useCallback, useEffect, useRef, useState } from "react";
import { readWorkspace } from "../services/api";
import type { Workspace } from "../types/workspace";

export function useWorkspace() {
  const [data, setData] = useState<Workspace | null>(null);
  const [connection, setConnection] = useState<"connecting" | "connected" | "disconnected">("connecting");
  const sequence = useRef(0);
  const refresh = useCallback(async () => {
    const version = ++sequence.current;
    try {
      const value = await readWorkspace();
      if (version === sequence.current) {
        setData(value);
        setConnection("connected");
      }
    } catch {
      if (version === sequence.current) {
        setData(null);
        setConnection("disconnected");
      }
    }
  }, []);
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      await refresh();
      if (active) timer = setTimeout(poll, 4000);
    }
    void poll();
    return () => { active = false; clearTimeout(timer); sequence.current++; };
  }, [refresh]);
  return { data, connection, refresh };
}
