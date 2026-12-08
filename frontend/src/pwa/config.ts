import type { ManifestOptions } from "vite-plugin-pwa";

/**
 * Commercial identity for the installable app. Kept in one module so the Vite plugin and the
 * tests assert the same values. No external asset URLs: every icon ships from `public/`.
 */
export const PWA_MANIFEST: Partial<ManifestOptions> = {
  id: "/",
  name: "CareerOS",
  short_name: "CareerOS",
  description:
    "A private workspace for your job search: applications, resumes, interviews and analytics.",
  start_url: "/",
  scope: "/",
  display: "standalone",
  background_color: "#f5f6f8",
  theme_color: "#4f46e5",
  icons: [
    { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
    { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
    {
      src: "/icons/icon-maskable-512.png",
      sizes: "512x512",
      type: "image/png",
      purpose: "maskable",
    },
  ],
};

/**
 * Workbox precaches the built application shell only.
 *
 * There is deliberately no `runtimeCaching`: every `/api` response is private career data, so
 * the service worker never stores API responses, files, tokens or credentials. The navigation
 * fallback serves the cached shell for SPA routes and is denied for API/ops paths.
 */
export const PWA_WORKBOX = {
  globPatterns: ["**/*.{js,css,html,svg,ico,woff2}"],
  navigateFallback: "/index.html",
  navigateFallbackDenylist: [/^\/api\//, /^\/health$/, /^\/ready$/],
  cleanupOutdatedCaches: true,
  skipWaiting: false,
  clientsClaim: false,
};

export const PWA_OPTIONS = {
  registerType: "prompt" as const,
  injectRegister: null,
  // Manifest icons are precached automatically; this covers Safari's home-screen icon.
  includeAssets: ["icons/apple-touch-icon.png"],
  manifest: PWA_MANIFEST,
  workbox: PWA_WORKBOX,
  devOptions: { enabled: false },
};
