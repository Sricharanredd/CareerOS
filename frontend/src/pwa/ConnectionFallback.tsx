import { Compass, RefreshCw, ServerCrash, WifiOff } from "lucide-react";

import { useAuth } from "@/auth/AuthProvider";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Feedback";
import { useConnectivity } from "@/pwa/useConnectivity";

/**
 * Shown when the session cannot be restored because the server is unreachable. Keeps the app
 * shell honest: the workspace is not signed out, it is simply not available yet.
 */
export function ConnectionFallback() {
  const { retrySession } = useAuth();
  const { status } = useConnectivity();

  const offline = status === "offline";
  const checking = status === "checking";
  const Icon = offline ? WifiOff : ServerCrash;

  return (
    <div className="flex min-h-screen items-center justify-center bg-bg px-5 py-12">
      <div className="w-full max-w-sm text-center">
        <span className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-accent to-teal text-white">
          <Compass className="h-6 w-6" aria-hidden />
        </span>
        <div className="mt-5 flex justify-center text-muted">
          {checking ? <Spinner /> : <Icon className="h-5 w-5" aria-hidden />}
        </div>
        <h1 className="mt-3 text-lg font-semibold tracking-tight text-fg">
          {checking
            ? "Reconnecting…"
            : offline
              ? "You're offline"
              : "CareerOS can't reach the server"}
        </h1>
        <p className="mt-1.5 text-sm leading-relaxed text-muted">
          {checking
            ? "Checking whether your workspace is available."
            : offline
              ? "The app shell is still here, but signing in and loading your workspace need a connection."
              : "The browser is online but the backend is not responding. Your data has not been changed."}
        </p>
        <Button
          variant="primary"
          className="mt-5"
          icon={<RefreshCw className="h-4 w-4" aria-hidden />}
          onClick={retrySession}
          disabled={checking}
        >
          Try again
        </Button>
      </div>
    </div>
  );
}
