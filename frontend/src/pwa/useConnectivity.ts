import { useCallback, useEffect, useRef, useState } from "react";

import { API_REACHABILITY_EVENT } from "@/lib/connectivity";

export type Connectivity = "checking" | "online" | "offline" | "server-unreachable";

/** Public, non-sensitive meta endpoint already served under `/api`. */
export const CONNECTIVITY_PROBE = "/api/v1/auth/meta";
export const CONNECTIVITY_POLL_MS = 30_000;

function browserOffline(): boolean {
  return typeof navigator !== "undefined" && navigator.onLine === false;
}

/**
 * Browser connectivity plus backend reachability.
 *
 * `navigator.onLine` alone cannot prove the server is reachable, so "online" is only claimed
 * after an API probe or a real API response succeeds. No response data is retained.
 */
export function useConnectivity() {
  const [status, setStatus] = useState<Connectivity>(() =>
    browserOffline() ? "offline" : "checking",
  );
  const disposed = useRef(false);

  const check = useCallback(async () => {
    if (browserOffline()) {
      if (!disposed.current) setStatus("offline");
      return;
    }
    try {
      const response = await fetch(CONNECTIVITY_PROBE, {
        cache: "no-store",
        credentials: "omit",
      });
      if (disposed.current) return;
      setStatus(browserOffline() ? "offline" : response.ok ? "online" : "server-unreachable");
    } catch {
      if (!disposed.current) setStatus(browserOffline() ? "offline" : "server-unreachable");
    }
  }, []);

  useEffect(() => {
    disposed.current = false;
    const onOffline = () => setStatus("offline");
    const onOnline = () => {
      setStatus("checking");
      void check();
    };
    const onReachability = (event: Event) => {
      const reachable = (event as CustomEvent<boolean>).detail;
      setStatus(reachable ? "online" : "server-unreachable");
    };

    window.addEventListener("offline", onOffline);
    window.addEventListener("online", onOnline);
    window.addEventListener(API_REACHABILITY_EVENT, onReachability);
    void check();
    const timer = window.setInterval(() => void check(), CONNECTIVITY_POLL_MS);

    return () => {
      disposed.current = true;
      window.removeEventListener("offline", onOffline);
      window.removeEventListener("online", onOnline);
      window.removeEventListener(API_REACHABILITY_EVENT, onReachability);
      window.clearInterval(timer);
    };
  }, [check]);

  return { status, check };
}
