import { describe, expect, it } from "vitest";

import { PWA_MANIFEST, PWA_OPTIONS, PWA_WORKBOX } from "@/pwa/config";

describe("PWA configuration", () => {
  it("ships a local, installable manifest", () => {
    expect(PWA_MANIFEST.name).toBe("CareerOS");
    expect(PWA_MANIFEST.start_url).toBe("/");
    expect(PWA_MANIFEST.display).toBe("standalone");

    const icons = PWA_MANIFEST.icons ?? [];
    expect(icons.some((icon) => icon.purpose === "maskable")).toBe(true);
    for (const icon of icons) {
      expect(icon.src).toMatch(/^\/icons\/[a-z0-9-]+\.png$/);
    }
  });

  it("prompts before activating a new version", () => {
    expect(PWA_OPTIONS.registerType).toBe("prompt");
    expect(PWA_WORKBOX.skipWaiting).toBe(false);
    expect(PWA_WORKBOX.clientsClaim).toBe(false);
    expect(PWA_WORKBOX.cleanupOutdatedCaches).toBe(true);
  });

  it("precaches the built shell only and never caches API responses", () => {
    expect(PWA_WORKBOX.navigateFallback).toBe("/index.html");
    expect(PWA_WORKBOX).not.toHaveProperty("runtimeCaching");
    expect(PWA_WORKBOX.globPatterns).not.toContain("**/*.json");
    expect(PWA_WORKBOX.globPatterns?.join(" ")).not.toMatch(/api/i);

    const denylist = PWA_WORKBOX.navigateFallbackDenylist ?? [];
    const blocked = (path: string) => denylist.some((pattern) => pattern.test(path));
    expect(blocked("/api/v1/auth/me")).toBe(true);
    expect(blocked("/health")).toBe(true);
    expect(blocked("/ready")).toBe(true);
    expect(blocked("/applications")).toBe(false);
  });
});
