# AgentControl dashboard (`apps/web`)

Next.js 16 (App Router) + TypeScript + Tailwind CSS 4 dashboard for AgentControl: analytics, agent identity and
access policies, and traces in one app with a single project / environment / time-range selector (kept in the URL).

## Run locally

Prerequisites: Node 22.12+ (24 recommended), the control API running on `http://localhost:8000` with `AUTH_MODE=dev`.

```bash
# from the repo root: start the API (Postgres must be running and migrated)
DATABASE_URL='postgresql+asyncpg://localhost/agentcontrol?host=/tmp' \
  uv run uvicorn --factory agentcontrol_api.main:app_factory --app-dir apps/api --port 8000

# dashboard
cd apps/web
cp .env.example .env.local      # API_URL, NEXT_PUBLIC_AUTH_MODE=dev
npm install
npm run dev                     # http://localhost:3000
```

Sign in with any e-mail (dev mode). New users land on `/onboarding`: create an organization and project, generate
an SDK key (shown once), copy the SDK snippet, then wait for “Connected”.

| Script              | What it does                                   |
| ------------------- | ---------------------------------------------- |
| `npm run dev`       | dev server                                     |
| `npm run build`     | production build (`output: "standalone"`)      |
| `npm run lint`      | ESLint (next/core-web-vitals + typescript)     |
| `npm run typecheck` | `tsc --noEmit`                                 |
| `npm test`          | Vitest unit tests (`tests/`)                   |

## Environment

| Variable                           | Where           | Notes                                                                 |
| ---------------------------------- | --------------- | --------------------------------------------------------------------- |
| `API_URL`                          | server, runtime | Control API base URL. Never sent to the browser.                      |
| `SDK_API_URL`                      | server, runtime | Optional. URL shown in the SDK snippet if it differs from `API_URL`.   |
| `NEXT_PUBLIC_AUTH_MODE`            | build time      | `dev` (e-mail only, local) or `firebase`.                             |
| `NEXT_PUBLIC_FIREBASE_API_KEY`     | build time      | Firebase web config (firebase mode only).                             |
| `NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN` | build time      |                                                                       |
| `NEXT_PUBLIC_FIREBASE_PROJECT_ID`  | build time      |                                                                       |
| `COOKIE_SECURE`                    | server, runtime | Set `false` only to test a production build over plain http locally.  |

`NEXT_PUBLIC_*` values are inlined at build time, so pass them as Docker build args.

## Auth and the API proxy (security model)

- The browser only talks to this Next.js server. All API calls go to `/api/proxy/v1/...`.
- `POST /api/session` logs in (dev: `{email}` → server calls `POST /v1/auth/dev-login`; firebase: `{idToken}`),
  verifies the token with `GET /v1/me`, and stores it in the `ac_session` cookie: `HttpOnly`, `SameSite=Lax`,
  `Secure` in production, `Max-Age` = token expiry (max 12 h). `DELETE /api/session` logs out.
- `app/api/proxy/[...path]` forwards to `API_URL` with `Authorization: Bearer <cookie>`:
  - only `v1/...` paths; `v1/events`, `v1/discovery`, `v1/policy`, `v1/sdk` (SDK-only) and `v1/auth` are blocked;
    `.`/`..`/encoded separators are rejected;
  - mutating methods require an `Origin` matching `Host` / `X-Forwarded-Host` (CSRF);
  - forwards only `accept`, `content-type`, `x-request-id`; returns only `content-type`, `x-request-id`; cookies are
    never forwarded in either direction; status code and body pass through; an upstream 401 clears the cookie.
- `proxy.ts` (Next 16's name for middleware) redirects requests without a session cookie to `/login?next=…`
  (same-origin paths only).
- Firebase mode lazy-loads `@firebase/app` + `@firebase/auth` (email/password and Google). `onIdTokenChanged`
  re-posts the rotated ID token so the cookie stays fresh; the login page silently resumes an existing Firebase
  session. Dev mode never downloads Firebase.

The pure rules live in `lib/proxy-rules.ts` and are unit-tested.

## UI conventions

- Components: shadcn/ui (`components/ui/`, radix base, "nova" preset, neutral theme) on Tailwind v4 CSS variables;
  light/dark via `next-themes` (System / Light / Dark in the account menu). Add more with
  `npx shadcn@4.22.1 add <component>`.
- One status language (`lib/status.ts`, `components/status.tsx`): critical = "Needs fix" (red, AlertOctagon),
  warning = "Needs attention" (amber, AlertTriangle), healthy = "Healthy" (green, CheckCircle2), info = "FYI".
  Colour is always paired with an icon and text.
- Overview is triage-first and driven by `GET /v1/projects/{id}/insights`; nav badges come from the same findings
  (security → Security, policy → Policies, reliability → Traces, data → Overview, setup → Settings). Finding links keep
  the current project/env/range (`withScope`).
- Don't run `next dev` against a `.next` left by `next build`; delete `.next` first (stale output causes a reload loop).

## Layout

```
app/
  api/session/route.ts           login / logout (sets HttpOnly cookie)
  api/proxy/[...path]/route.ts   allowlisted, CSRF-checked API proxy
  login/                         dev e-mail or Firebase sign-in
  onboarding/                    org → project → key (shown once) → snippet → first event
  (dashboard)/                   shell (sidebar + project/env/range bar) and screens:
    overview, agents, agents/[agentId], traces, traces/[traceId], policies, security, settings
components/ui/                   Button, Card, Badge, Table, Dialog/ConfirmDialog, Select, Input, Toggle,
                                 EmptyState, Skeleton, Timestamp, ErrorState …
lib/api.ts                       typed client + response types for every endpoint
lib/scope.tsx                    project / environment / range context (URL query: project, env, range)
lib/trace-tree.ts                span tree builder for the trace waterfall (pure)
lib/agent-tree.ts                agent hierarchy builder (pure)
lib/proxy-rules.ts               proxy allowlist, CSRF origin check, header filters (pure)
proxy.ts                         auth redirect middleware
tests/                           Vitest unit tests
```

Timestamps from the API are UTC; the UI renders local time with the UTC value in a tooltip. No metric is
hard-coded; everything comes from the backend. Prompt/response bodies are never displayed.

## Docker / Cloud Run

```bash
docker build -t agentcontrol-web \
  --build-arg NEXT_PUBLIC_AUTH_MODE=firebase \
  --build-arg NEXT_PUBLIC_FIREBASE_API_KEY=... \
  --build-arg NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN=... \
  --build-arg NEXT_PUBLIC_FIREBASE_PROJECT_ID=... .
docker run -p 8080:8080 -e API_URL=https://api.example.com agentcontrol-web
```

Multi-stage build, standalone output, runs as a non-root user on `PORT=8080`.
