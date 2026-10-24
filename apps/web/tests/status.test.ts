import { describe, expect, it } from "vitest";
import {
  SEVERITY,
  globMatch,
  isEffectivelyProtected,
  navBadge,
  navCounts,
  runHealth,
  sortWorstFirst,
  toSeverity,
  withScope,
  worst,
} from "@/lib/status";

describe("severity mapping", () => {
  it("has one label per severity", () => {
    expect(SEVERITY.critical.label).toBe("Needs fix");
    expect(SEVERITY.warning.label).toBe("Needs attention");
    expect(SEVERITY.healthy.label).toBe("Healthy");
    expect(SEVERITY.info.label).toBe("FYI");
  });

  it("orders critical < warning < info < healthy", () => {
    expect(SEVERITY.critical.rank).toBeLessThan(SEVERITY.warning.rank);
    expect(SEVERITY.warning.rank).toBeLessThan(SEVERITY.info.rank);
    expect(SEVERITY.info.rank).toBeLessThan(SEVERITY.healthy.rank);
  });

  it("never maps unknown values to healthy", () => {
    expect(toSeverity("bogus")).toBe("info");
    expect(toSeverity(undefined)).toBe("info");
    expect(toSeverity("critical")).toBe("critical");
  });

  it("picks the worst and sorts worst-first stably", () => {
    expect(worst(["healthy", "warning", "info"])).toBe("warning");
    expect(worst([])).toBe("healthy");
    const rows = [
      { n: "a", s: "healthy" },
      { n: "b", s: "warning" },
      { n: "c", s: "critical" },
      { n: "d", s: "warning" },
    ];
    expect(sortWorstFirst(rows, (r) => r.s).map((r) => r.n)).toEqual(["c", "b", "d", "a"]);
  });
});

describe("insights -> nav badge counts", () => {
  const findings = [
    { severity: "critical", category: "security" },
    { severity: "warning", category: "security" },
    { severity: "warning", category: "policy" },
    { severity: "warning", category: "policy" },
    { severity: "critical", category: "reliability" },
    { severity: "info", category: "policy" },
    { severity: "warning", category: "data" },
    { severity: "info", category: "setup" },
    { severity: "warning", category: "unknown" },
  ];

  it("maps categories to pages and ignores info", () => {
    const c = navCounts(findings);
    expect(c["/security"]).toEqual({ critical: 1, warning: 1 });
    expect(c["/policies"]).toEqual({ critical: 0, warning: 2 });
    expect(c["/traces"]).toEqual({ critical: 1, warning: 0 });
    expect(c["/overview"]).toEqual({ critical: 0, warning: 1 });
    expect(c["/settings"]).toBeUndefined();
  });

  it("colours the badge by the worst severity", () => {
    const c = navCounts(findings);
    expect(navBadge(c["/security"])).toEqual({ count: 2, severity: "critical" });
    expect(navBadge(c["/policies"])).toEqual({ count: 2, severity: "warning" });
    expect(navBadge(undefined)).toBeNull();
    expect(navBadge({ critical: 0, warning: 0 })).toBeNull();
  });
});

describe("finding href + scope merge", () => {
  const scope = { project: "p1", env: "e1", range: "7d" };

  it("adds scope to a bare path", () => {
    expect(withScope("/policies", scope)).toBe("/policies?project=p1&env=e1&range=7d");
  });

  it("keeps the finding's own query params and hash", () => {
    expect(withScope("/security?decision=WOULD_DENY", scope)).toBe(
      "/security?decision=WOULD_DENY&project=p1&env=e1&range=7d",
    );
    expect(withScope("/policies#tools", scope)).toBe("/policies?project=p1&env=e1&range=7d#tools");
    expect(withScope("/traces?status=error&range=1h", scope)).toBe("/traces?status=error&range=1h&project=p1&env=e1");
  });

  it("omits empty scope values", () => {
    expect(withScope("/settings#keys", { project: "p1", env: null })).toBe("/settings?project=p1#keys");
  });

  it("rejects non-relative hrefs", () => {
    expect(withScope("https://evil.test/x", scope)).toBe("/overview?project=p1&env=e1&range=7d");
    expect(withScope("//evil.test", scope)).toBe("/overview?project=p1&env=e1&range=7d");
  });
});

describe("tool protection", () => {
  it("matches simple globs", () => {
    expect(globMatch("pay*", "payments.execute")).toBe(true);
    expect(globMatch("a?c", "abc")).toBe(true);
    expect(globMatch("a.c", "abc")).toBe(false);
  });
  it("treats pattern matches as protected", () => {
    expect(isEffectivelyProtected({ tool_key: "issue_refund", protected: false }, ["issue_*"])).toBe(true);
    expect(isEffectivelyProtected({ tool_key: "lookup", protected: false }, ["issue_*"])).toBe(false);
  });
});

describe("runHealth", () => {
  it("is red for failures and amber for blocked calls", () => {
    expect(runHealth({ status: "error", errors: 0, denials: 0, would_denials: 0 }).status).toBe("critical");
    expect(runHealth({ status: "ok", errors: 2, denials: 1, would_denials: 0 }).status).toBe("critical");
    expect(runHealth({ status: "ok", errors: 0, denials: 1, would_denials: 0 }).status).toBe("warning");
    expect(runHealth({ status: "ok", errors: 0, denials: 0, would_denials: 3 }).status).toBe("warning");
    expect(runHealth({ status: "ok", errors: 0, denials: 0, would_denials: 0 }).status).toBe("healthy");
  });
});
