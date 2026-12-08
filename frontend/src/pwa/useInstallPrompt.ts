import { useCallback, useSyncExternalStore } from "react";

export interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

export type InstallOutcome = "accepted" | "dismissed" | "unavailable";

function isStandalone(): boolean {
  if (typeof window === "undefined") return false;
  const displayMode = window.matchMedia?.("(display-mode: standalone)").matches ?? false;
  const iosStandalone = (navigator as Navigator & { standalone?: boolean }).standalone === true;
  return displayMode || iosStandalone;
}

export function isIosDevice(): boolean {
  if (typeof navigator === "undefined") return false;
  return /iphone|ipad|ipod/i.test(navigator.userAgent);
}

interface InstallState {
  canInstall: boolean;
  installed: boolean;
  isIos: boolean;
}

let deferredPrompt: BeforeInstallPromptEvent | null = null;
let installed = isStandalone();
const listeners = new Set<() => void>();
let snapshot: InstallState = {
  canInstall: false,
  installed,
  isIos: isIosDevice(),
};

function emit() {
  snapshot = { canInstall: Boolean(deferredPrompt) && !installed, installed, isIos: isIosDevice() };
  listeners.forEach((listener) => listener());
}

// Captured at module load so the prompt is not missed while React mounts.
if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    deferredPrompt = event as BeforeInstallPromptEvent;
    emit();
  });
  window.addEventListener("appinstalled", () => {
    deferredPrompt = null;
    installed = true;
    emit();
  });
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function getSnapshot(): InstallState {
  return snapshot;
}

/**
 * Only prompts after an explicit user action, so a dismissal is never repeated by us.
 * `canInstall` is false when the browser has not offered an install prompt; callers can
 * fall back to manual instructions or hide the action.
 */
export function useInstallPrompt() {
  const state = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);

  const promptInstall = useCallback(async (): Promise<InstallOutcome> => {
    const event = deferredPrompt;
    if (!event) return "unavailable";
    await event.prompt();
    const choice = await event.userChoice;
    deferredPrompt = null;
    emit();
    return choice.outcome;
  }, []);

  return { ...state, promptInstall };
}
