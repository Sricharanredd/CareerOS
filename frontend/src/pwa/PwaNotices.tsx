import { RefreshCw } from "lucide-react";
import { useRegisterSW } from "virtual:pwa-register/react";

import { InlineAlert } from "@/components/ui/Feedback";
import { useConnectivity } from "@/pwa/useConnectivity";

/**
 * Offline is distinct from an unreachable backend: the first is a browser state, the second a
 * failed probe. Both are shown without claiming that server-backed actions will work.
 */
export function ConnectivityBanner({ className }: { className?: string }) {
  const { status, check } = useConnectivity();
  if (status === "online" || status === "checking") return null;

  const offline = status === "offline";
  return (
    <div className={className}>
      <InlineAlert
        tone={offline ? "warning" : "danger"}
        title={offline ? "You're offline" : "CareerOS can't reach the server"}
      >
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span>
            {offline
              ? "The app shell still opens, but your workspace data and any changes need a connection."
              : "The browser is online but the backend is not responding. Nothing you typed has been sent."}
          </span>
          <button
            type="button"
            onClick={() => void check()}
            className="inline-flex items-center gap-1 font-medium underline underline-offset-4"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden />
            Retry
          </button>
        </div>
      </InlineAlert>
    </div>
  );
}

/**
 * A waiting service worker never reloads the page on its own. The owner chooses when to update.
 */
export function UpdatePrompt() {
  const {
    needRefresh: [needRefresh, setNeedRefresh],
    updateServiceWorker,
  } = useRegisterSW();

  if (!needRefresh) return null;

  return (
    <div
      role="status"
      className="fixed bottom-4 left-4 z-[70] w-[calc(100vw-2rem)] max-w-sm rounded-xl border border-line bg-surface px-4 py-3 text-sm text-fg shadow-pop"
    >
      <p className="font-medium">A new version of CareerOS is ready.</p>
      <p className="mt-0.5 text-xs text-muted">Reload to pick it up. Nothing is lost in the process.</p>
      <div className="mt-3 flex items-center gap-2">
        <button
          type="button"
          onClick={() => void updateServiceWorker(true)}
          className="rounded-lg bg-accent px-3 py-1.5 text-[13px] font-medium text-accent-fg hover:bg-accent-hover"
        >
          Reload
        </button>
        <button
          type="button"
          onClick={() => setNeedRefresh(false)}
          className="rounded-lg px-3 py-1.5 text-[13px] font-medium text-muted hover:bg-surface-2 hover:text-fg"
        >
          Later
        </button>
      </div>
    </div>
  );
}
