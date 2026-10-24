# Policy semantics

A rule is `(agent | any-agent) + action [+ tool_key] [+ resource_pattern] → allow | deny`, with
an optional environment scope (null means all environments of the project), a priority and an
enabled flag.

**Which calls are checked?** Only *protected* tools. A tool is protected when it matches any of:
1. a local `Protect("tool")` or a glob such as `"payment_*"` in the plugin,
2. the dashboard tool registry (`protected = true`, with an optional action and resource argument),
3. the project's protected glob patterns.

Unprotected tools are observed only and never call the policy service.

**Action mapping:** documented locally with `Protect(tool, action=..., resource=<arg name>)` or in
the dashboard. Without a mapping, the action defaults to the tool name, which means an unknown
tool in a protected namespace (e.g. `payment_refund`) has no allow rule and is **denied**.

**Evaluation order** (`services/policy_engine.py`, pure and fully unit-tested):
1. The agent is not registered in this project, environment and installation → `DENY UNKNOWN_AGENT`.
2. The agent's status is `blocked` → `DENY AGENT_BLOCKED`.
3. Enabled rules for this action are collected: same agent or any-agent, optional `tool_key`
   equality, and an optional resource glob. A rule with a resource pattern never matches a call
   without a resource.
4. Any matching `deny` → `DENY EXPLICIT_DENY`. **Deny overrides allow regardless of priority.**
5. Any matching `allow` → `ALLOW EXPLICIT_ALLOW`.
6. Otherwise → `DENY MISSING_PERMISSION`.

**Resource patterns** are literal except `*` (any run of characters) and `?` (one character).
User regex is not supported. Patterns are capped at 256 characters.

**Modes** are set per environment in the dashboard and returned by every decision:
- `enforce`: a denial returns a structured error to the agent, and the handler never runs.
- `observe`: the decision is still computed and recorded as `WOULD_DENY`, and the call proceeds.
  The dashboard labels these "Would deny — NOT blocked".
- The SDK's `enforcement_mode=` overrides locally for staged rollouts and is recorded in the
  decision's `mode`.

**Availability:** if the decision can't be established within `policy_timeout_s` (750 ms), or the
call errors, the result is `DENY POLICY_TIMEOUT` / `POLICY_UNAVAILABLE` / `POLICY_AUTH_FAILED`.

**Revisioning:** each create, update or delete bumps `projects.policy_version` and writes a
`policy_revisions` snapshot with author and timestamp. `PATCH` accepts `expected_version` for
optimistic concurrency. Decisions store `policy_id`, `policy_version` and `mode`, and record the
resource only as a hash.
