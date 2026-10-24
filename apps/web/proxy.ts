// Next.js 16 renamed `middleware.ts` to `proxy.ts`; this is the auth middleware.
import { type NextRequest, NextResponse } from "next/server";
import { SESSION_COOKIE } from "@/lib/proxy-rules";

export function proxy(req: NextRequest) {
  if (req.cookies.get(SESSION_COOKIE)?.value) return NextResponse.next();
  const url = req.nextUrl.clone();
  const next = req.nextUrl.pathname + req.nextUrl.search;
  url.pathname = "/login";
  url.search = next && next !== "/" ? `?next=${encodeURIComponent(next)}` : "";
  return NextResponse.redirect(url);
}

export const config = {
  // Everything except the login page, API route handlers and static assets.
  matcher: ["/((?!login|api/|_next/static|_next/image|favicon.ico|robots.txt).*)"],
};
