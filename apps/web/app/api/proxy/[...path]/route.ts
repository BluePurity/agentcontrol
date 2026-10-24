import { type NextRequest, NextResponse } from "next/server";
import {
  ALLOWED_METHODS,
  FORWARD_REQUEST_HEADERS,
  FORWARD_RESPONSE_HEADERS,
  SESSION_COOKIE,
  isMutatingMethod,
  passesCsrfCheck,
  pickHeaders,
  resolveProxyPath,
} from "@/lib/proxy-rules";
import { apiUrl } from "@/lib/server-env";

export const dynamic = "force-dynamic";

const MAX_BODY_BYTES = 256 * 1024;
const UPSTREAM_TIMEOUT_MS = 30_000;

function json(status: number, detail: string): NextResponse {
  return NextResponse.json({ detail }, { status, headers: { "cache-control": "no-store" } });
}

async function handle(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }): Promise<Response> {
  const method = req.method.toUpperCase();
  if (!ALLOWED_METHODS.has(method)) return json(405, "method not allowed");

  const { path } = await ctx.params;
  const upstreamPath = resolveProxyPath(path);
  if (!upstreamPath) return json(404, "not found");

  if (
    !passesCsrfCheck({
      method,
      origin: req.headers.get("origin"),
      host: req.headers.get("host"),
      forwardedHost: req.headers.get("x-forwarded-host"),
    })
  ) {
    return json(403, "cross-origin request rejected");
  }

  const token = req.cookies.get(SESSION_COOKIE)?.value;
  if (!token) return json(401, "not authenticated");

  const headers = pickHeaders(req.headers, FORWARD_REQUEST_HEADERS);
  headers.set("authorization", `Bearer ${token}`);

  let body: ArrayBuffer | undefined;
  if (isMutatingMethod(method)) {
    body = await req.arrayBuffer();
    if (body.byteLength > MAX_BODY_BYTES) return json(413, "request too large");
    if (body.byteLength === 0) body = undefined;
  }

  const target = `${apiUrl()}/${upstreamPath.split("/").map(encodeURIComponent).join("/")}${req.nextUrl.search}`;
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method,
      headers,
      body,
      redirect: "manual",
      cache: "no-store",
      signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS),
    });
  } catch {
    return json(502, "API unavailable");
  }

  const outHeaders = pickHeaders(upstream.headers, FORWARD_RESPONSE_HEADERS);
  outHeaders.set("cache-control", "no-store");
  const noBody = upstream.status === 204 || upstream.status === 304 || method === "HEAD";
  const res = new NextResponse(noBody ? null : await upstream.arrayBuffer(), {
    status: upstream.status,
    headers: outHeaders,
  });
  // Expired / invalid session: drop the cookie so navigation goes back to /login.
  if (upstream.status === 401) res.cookies.delete(SESSION_COOKIE);
  return res;
}

export const GET = handle;
export const POST = handle;
export const PATCH = handle;
export const DELETE = handle;
export const PUT = handle;
