import { Download } from "lucide-react";

import { useToast } from "@/components/ui/Toast";
import { useInstallPrompt } from "@/pwa/useInstallPrompt";

/**
 * Install is only offered when the browser can install or when iOS needs manual instructions.
 * It is never shown automatically and never prompts twice: the browser event is consumed once.
 */
export function InstallMenuItem({ onDone }: { onDone: () => void }) {
  const { canInstall, installed, isIos, promptInstall } = useInstallPrompt();
  const { toast, success } = useToast();

  if (installed || (!canInstall && !isIos)) return null;

  async function install() {
    onDone();
    const outcome = await promptInstall();
    if (outcome === "accepted") {
      success("Installing CareerOS…");
      return;
    }
    if (outcome === "unavailable") {
      toast("Use your browser's menu and choose “Install CareerOS” or “Add to Home Screen”.", "info");
    }
  }

  return (
    <button
      type="button"
      role="menuitem"
      onClick={() => void install()}
      className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-sm text-muted hover:bg-surface-2 hover:text-fg"
    >
      <Download className="h-4 w-4" aria-hidden />
      Install app
    </button>
  );
}
