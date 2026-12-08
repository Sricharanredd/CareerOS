import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  csrfHeaders,
  downloadFile,
  fieldErrors,
  readCookie,
  setAccessToken,
  setUnauthorizedHandler,
  toQuery,
} from "@/lib/api";

describe("ApiError.fromResponse", () => {
  it("parses the backend error envelope", async () => {
    const response = new Response(
      JSON.stringify({
        error: {
          code: "duplicate_application",
          message: "A similar application already exists.",
          details: { matches: [] },
          request_id: "req-123",
        },
      }),
      { status: 409, headers: { "content-type": "application/json" } },
    );

    const error = await ApiError.fromResponse(response);
    expect(error.status).toBe(409);
    expect(error.code).toBe("duplicate_application");
    expect(error.message).toContain("similar application");
    expect(error.requestId).toBe("req-123");
    expect(error.details).toEqual({ matches: [] });
  });

  it("falls back to a friendly message when the body is not JSON", async () => {
    const response = new Response("upstream exploded", { status: 500 });
    const error = await ApiError.fromResponse(response);
    expect(error.code).toBe("http_500");
    expect(error.message).toBe("Something went wrong on the server.");
  });
});

describe("fieldErrors", () => {
  it("maps validation details to field messages", () => {
    const error = new ApiError(422, "validation_error", "Some fields are invalid.", [
      { field: "title", msg: "String should have at least 1 character" },
    ]);
    expect(fieldErrors(error)).toEqual({
      title: "String should have at least 1 character",
    });
  });

  it("ignores non-validation errors", () => {
    expect(fieldErrors(new ApiError(409, "conflict", "Conflict"))).toEqual({});
  });
});

describe("toQuery", () => {
  it("skips empty values and keeps false flags out", () => {
    expect(toQuery({ a: "x", b: null, c: undefined, d: false, e: true })).toBe("?a=x&e=true");
    expect(toQuery({})).toBe("");
  });
});

describe("cookies", () => {
  it("reads the CSRF cookie and builds the header", () => {
    document.cookie = "careeros_csrf=token-abc; path=/";
    expect(readCookie("careeros_csrf")).toBe("token-abc");
    expect(csrfHeaders()).toEqual({ "X-CSRF-Token": "token-abc" });
  });
});

function fileResponse() {
  return new Response(new Blob(["resume"]), {
    status: 200,
    headers: {
      "content-type": "application/pdf",
      "content-disposition": 'attachment; filename="resume.pdf"',
    },
  });
}

function tokenResponse() {
  return new Response(JSON.stringify({ access_token: "fresh", token_type: "bearer" }), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
}

function unauthorizedResponse() {
  return new Response(
    JSON.stringify({ error: { code: "unauthorized", message: "Your session has expired." } }),
    { status: 401, headers: { "content-type": "application/json" } },
  );
}

describe("downloadFile", () => {
  afterEach(() => {
    setAccessToken(null);
    setUnauthorizedHandler(null);
    vi.unstubAllGlobals();
  });

  it("refreshes the session and retries the download once", async () => {
    setAccessToken("expired");
    document.cookie = "careeros_csrf=csrf-1; path=/";
    const sent: (string | null)[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        if (String(input).endsWith("/auth/refresh")) return tokenResponse();
        const auth = new Headers(init?.headers).get("Authorization");
        sent.push(auth);
        return auth === "Bearer fresh" ? fileResponse() : unauthorizedResponse();
      }),
    );
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    URL.createObjectURL = vi.fn(() => "blob:test");
    URL.revokeObjectURL = vi.fn();
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);

    await downloadFile("/resumes/r1/download", "resume.pdf");

    expect(sent).toEqual(["Bearer expired", "Bearer fresh"]);
    expect(onUnauthorized).not.toHaveBeenCalled();
    expect(click).toHaveBeenCalledTimes(1);
  });

  it("signs the user out when the refresh token is rejected", async () => {
    setAccessToken("expired");
    document.cookie = "careeros_csrf=csrf-1; path=/";
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) =>
        String(input).endsWith("/auth/refresh") ? unauthorizedResponse() : unauthorizedResponse(),
      ),
    );
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);

    await expect(downloadFile("/resumes/r1/download", "resume.pdf")).rejects.toBeInstanceOf(
      ApiError,
    );
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("stops after one retry when the download is still unauthorized", async () => {
    setAccessToken("expired");
    document.cookie = "careeros_csrf=csrf-1; path=/";
    const fetchMock = vi.fn(async (input: RequestInfo | URL) =>
      String(input).endsWith("/auth/refresh") ? tokenResponse() : unauthorizedResponse(),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(downloadFile("/resumes/r1/download", "resume.pdf")).rejects.toBeInstanceOf(
      ApiError,
    );
    const downloadCalls = fetchMock.mock.calls.filter(
      ([input]) => !String(input).endsWith("/auth/refresh"),
    );
    expect(downloadCalls).toHaveLength(2);
  });
});
