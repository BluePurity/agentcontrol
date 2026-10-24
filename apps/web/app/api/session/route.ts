import { type NextRequest, NextResponse } from "next/server";
import { SESSION_COOKIE, passesCsrfCheck, tokenMaxAge } from "@/lib/proxy-rules";
import { apiUrl, authMode, cookieSecure } from "@/lib/server-env";

export const dynamic = "force-dynamic";

function json(status: number, body: Record<string, unknown>): NextResponse {
  return NextResponse.json(body, { status, headers: { "cache-control": "no-store" } });
}

function csrfOk(req: NextRequest): boolean {
  return passesCsrfCheck({
    method: req.method,
    origin: req.headers.get("origin"),
    host: req.headers.get("host"),
    forwardedHost: req.headers.get("x-forwarded-host"),
  });
}

async function upstream(path: string, init: RequestInit): Promise<Response | null> {
  try {
    return await fetch(`${apiUrl()}${path}`, { ...init, cache: "no-store", signal: AbortSignal.timeout(15_000) });
  } catch {
    return null;
  }
}

/** Log in: dev mode takes {email}; firebase mode takes {idToken}. Sets the HttpOnly session cookie. */
export async function POST(req: NextRequest): Promise<Response> {
  if (!csrfOk(req)) return json(403, { detail: "cross-origin request rejected" });
  let payload: { email?: unknown; idToken?: unknown };
  try {
    payload = await req.json();
  } catch {
    return json(400, { detail: "invalid JSON body" });
  }

  let token: string;
  if (authMode() === "dev") {
    if (typeof payload.email !== "string" || payload.email.length > 254) {
      return json(400, { detail: "email is required" });
    }
    const res = await upstream("/v1/auth/dev-login", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ email: payload.email }),
    });
    if (!res) return json(502, { detail: "API unavailable" });
    if (!res.ok) {
      const detail = res.status === 422 ? "enter a valid e-mail address" : `login failed (${res.status})`;
      return json(res.status === 422 ? 400 : res.status, { detail, request_id: res.headers.get("x-request-id") });
    }
    const body = (await res.json()) as { token?: string };
    if (!body.token) return json(502, { detail: "API returned no token" });
    token = body.token;
  } else {
    if (typeof payload.idToken !== "string" || payload.idToken.length > 8192) {
      return json(400, { detail: "idToken is required" });
    }
    token = payload.idToken;
  }

  // Verify the token against the API before trusting it as a session.
  const me = await upstream("/v1/me", { headers: { authorization: `Bearer ${token}` } });
  if (!me) return json(502, { detail: "API unavailable" });
  if (!me.ok) {
    return json(me.status === 401 ? 401 : me.status, {
      detail: me.status === 401 ? "sign-in was not accepted" : `session check failed (${me.status})`,
      request_id: me.headers.get("x-request-id"),
    });
  }

  const res = json(200, { ok: true });
  res.cookies.set(SESSION_COOKIE, token, {
    httpOnly: true,
    secure: cookieSecure(),
    sameSite: "lax",
    path: "/",
    maxAge: tokenMaxAge(token, Date.now()),
  });
  return res;
}

/** Log out: clear the session cookie. */
export async function DELETE(req: NextRequest): Promise<Response> {
  if (!csrfOk(req)) return json(403, { detail: "cross-origin request rejected" });
  const res = json(200, { ok: true });
  res.cookies.set(SESSION_COOKIE, "", {
    httpOnly: true,
    secure: cookieSecure(),
    sameSite: "lax",
    path: "/",
    maxAge: 0,
  });
  return res;
}
