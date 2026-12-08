/**
 * Cross-module connectivity signal.
 *
 * The API client reports whether the server answered; the UI listens so it can tell a browser
 * that is offline apart from a browser that is online but cannot reach CareerOS. No data is
 * stored here.
 */
export const API_REACHABILITY_EVENT = "careeros:api-reachability";

export function reportApiReachability(reachable: boolean): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent<boolean>(API_REACHABILITY_EVENT, { detail: reachable }));
}
