import { describe, expect, it } from "vitest";
import {
  FORWARD_REQUEST_HEADERS,
  FORWARD_RESPONSE_HEADERS,
  isAllowedProxyPath,
  originMatchesHost,
  passesCsrfCheck,
  pickHeaders,
  resolveProxyPath,
  safeNextPath,
  tokenMaxAge,
} from "@/lib/proxy-rules";

const p = (s: string) => s.split("/");

describe("proxy path allowlist", () => {
  it.each([
    "v1/me",
    "v1/organizations",
    "v1/organizations/0b6c/projects",
    "v1/projects/abc/analytics/events",
    "v1/projects/abc/policies/xyz/revisions",
    "v1/projects/abc/traces/4bf92f3577b34da6a3ce929d0e0e4736",
  ])("allows %s", (path) => {
    expect(resolveProxyPath(p(path))).toBe(path);
  });

  it.each([
    "v1/events/batch",
    "v1/discovery/sync",
    "v1/policy/evaluate",
    "v1/sdk/config",
    "v1/Events/batch",
    "v1/auth/dev-login",
    "v2/me",
    "healthz",
    "v1",
    "internal/push",
    "docs",
  ])("blocks %s", (path) => {
    expect(isAllowedProxyPath(p(path))).toBe(false);
  });

  it("rejects traversal and odd segments", () => {
    expect(isAllowedProxyPath(["v1", "..", "events", "batch"])).toBe(false);
    expect(isAllowedProxyPath(["v1", "projects", "..", "..", "internal"])).toBe(false);
    expect(isAllowedProxyPath(["v1", "projects", "."])).toBe(false);
    expect(isAllowedProxyPath(["v1", "projects", ""])).toBe(false);
    expect(isAllowedProxyPath(["v1", "projects%2F..%2Fevents"])).toBe(false);
    expect(isAllowedProxyPath(["v1", "me/../../events"])).toBe(false);
    expect(isAllowedProxyPath(["v1", "me?x=1"])).toBe(false);
    expect(isAllowedProxyPath(undefined)).toBe(false);
    expect(isAllowedProxyPath([])).toBe(false);
  });
});

describe("CSRF origin check", () => {
  it("lets safe methods through regardless of origin", () => {
    expect(passesCsrfCheck({ method: "GET", origin: null, host: "app.example.com" })).toBe(true);
    expect(passesCsrfCheck({ method: "GET", origin: "https://evil.test", host: "app.example.com" })).toBe(true);
  });

  it.each(["POST", "PATCH", "DELETE", "PUT"])("requires matching origin for %s", (method) => {
    expect(passesCsrfCheck({ method, origin: "https://app.example.com", host: "app.example.com" })).toBe(true);
    expect(passesCsrfCheck({ method, origin: "https://evil.test", host: "app.example.com" })).toBe(false);
    expect(passesCsrfCheck({ method, origin: null, host: "app.example.com" })).toBe(false);
    expect(passesCsrfCheck({ method, origin: "null", host: "app.example.com" })).toBe(false);
  });

  it("compares host including port", () => {
    expect(originMatchesHost("http://localhost:3000", "localhost:3000")).toBe(true);
    expect(originMatchesHost("http://localhost:3001", "localhost:3000")).toBe(false);
    expect(originMatchesHost("http://LOCALHOST:3000", "localhost:3000")).toBe(true);
  });

  it("rejects look-alike and non-http origins", () => {
    expect(originMatchesHost("https://app.example.com.evil.test", "app.example.com")).toBe(false);
    expect(originMatchesHost("https://user@app.example.com", "app.example.com")).toBe(false);
    expect(originMatchesHost("file://app.example.com", "app.example.com")).toBe(false);
    expect(originMatchesHost("not a url", "app.example.com")).toBe(false);
    expect(originMatchesHost("https://app.example.com", null)).toBe(false);
  });

  it("prefers X-Forwarded-Host when present", () => {
    expect(
      passesCsrfCheck({
        method: "POST",
        origin: "https://dash.example.com",
        host: "internal:8080",
        forwardedHost: "dash.example.com, proxy.local",
      }),
    ).toBe(true);
    expect(
      passesCsrfCheck({ method: "POST", origin: "https://internal:8080", host: "internal:8080", forwardedHost: "dash.example.com" }),
    ).toBe(false);
  });
});

describe("header filtering", () => {
  it("forwards only allowlisted request headers", () => {
    const h = pickHeaders(
      new Headers({
        cookie: "ac_session=secret",
        authorization: "Bearer attacker",
        "content-type": "application/json",
        "x-request-id": "abc",
        "x-forwarded-for": "1.2.3.4",
      }),
      FORWARD_REQUEST_HEADERS,
    );
    expect(h.get("cookie")).toBeNull();
    expect(h.get("authorization")).toBeNull();
    expect(h.get("x-forwarded-for")).toBeNull();
    expect(h.get("content-type")).toBe("application/json");
    expect(h.get("x-request-id")).toBe("abc");
  });

  it("never passes set-cookie back", () => {
    const h = pickHeaders(new Headers({ "set-cookie": "a=b", "content-type": "application/json" }), FORWARD_RESPONSE_HEADERS);
    expect(h.get("set-cookie")).toBeNull();
    expect(h.get("content-type")).toBe("application/json");
  });
});

describe("tokenMaxAge", () => {
  const jwt = (claims: object) => `x.${Buffer.from(JSON.stringify(claims)).toString("base64url")}.y`;
  it("uses exp and caps it", () => {
    const now = 1_700_000_000_000;
    expect(tokenMaxAge(jwt({ exp: now / 1000 + 600 }), now)).toBe(600);
    expect(tokenMaxAge(jwt({ exp: now / 1000 + 10 * 86400 }), now)).toBe(12 * 3600);
    expect(tokenMaxAge(jwt({ exp: now / 1000 - 5 }), now)).toBe(0);
    expect(tokenMaxAge("opaque", now)).toBe(3600);
  });
});

describe("safeNextPath", () => {
  it("only allows same-origin paths", () => {
    expect(safeNextPath("/agents?project=1")).toBe("/agents?project=1");
    expect(safeNextPath("//evil.test")).toBe("/overview");
    expect(safeNextPath("/\\evil.test")).toBe("/overview");
    expect(safeNextPath("https://evil.test")).toBe("/overview");
    expect(safeNextPath("/login")).toBe("/overview");
    expect(safeNextPath(null)).toBe("/overview");
  });
});
