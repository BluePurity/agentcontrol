"use client";

import { Activity } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { ErrorNotice } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api";
import {
  AUTH_MODE,
  currentFirebaseUser,
  firebaseConfigured,
  postIdToken,
  signInWithEmail,
  signInWithGoogle,
} from "@/lib/firebase";
import { safeNextPath } from "@/lib/proxy-rules";

async function toError(res: Response): Promise<ApiError> {
  let detail = `Sign-in failed (HTTP ${res.status})`;
  let rid: string | null = null;
  try {
    const body = (await res.json()) as { detail?: string; request_id?: string };
    if (body.detail) detail = body.detail;
    rid = body.request_id ?? null;
  } catch {
    // ignore
  }
  return new ApiError(res.status, detail, rid);
}

export function LoginForm() {
  const params = useSearchParams();
  const next = safeNextPath(params.get("next"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState<null | "form" | "google" | "resume">(
    AUTH_MODE === "firebase" && firebaseConfigured() ? "resume" : null,
  );
  const [error, setError] = useState<unknown>(null);

  const done = () => window.location.assign(next);

  // Firebase mode: if Firebase still has a signed-in user, silently re-establish the session.
  useEffect(() => {
    if (AUTH_MODE !== "firebase" || !firebaseConfigured()) return;
    let cancelled = false;
    currentFirebaseUser()
      .then(async (user) => {
        if (!user || cancelled) return;
        const res = await postIdToken(user, true);
        if (res.ok && !cancelled) window.location.assign(next);
      })
      .catch(() => undefined)
      .finally(() => {
        if (!cancelled) setBusy(null);
      });
    return () => {
      cancelled = true;
    };
  }, [next]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy("form");
    try {
      let res: Response;
      if (AUTH_MODE === "dev") {
        res = await fetch("/api/session", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ email }),
          credentials: "same-origin",
        });
      } else {
        const user = await signInWithEmail(email, password);
        res = await postIdToken(user);
      }
      if (!res.ok) throw await toError(res);
      done();
    } catch (err) {
      setError(err instanceof ApiError ? err : new Error(firebaseMessage(err)));
      setBusy(null);
    }
  }

  async function onGoogle() {
    setError(null);
    setBusy("google");
    try {
      const user = await signInWithGoogle();
      const res = await postIdToken(user);
      if (!res.ok) throw await toError(res);
      done();
    } catch (err) {
      setError(err instanceof ApiError ? err : new Error(firebaseMessage(err)));
      setBusy(null);
    }
  }

  const misconfigured = AUTH_MODE === "firebase" && !firebaseConfigured();

  return (
    <Card className="w-full max-w-sm">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-lg">
          <Activity className="size-5" aria-hidden />
          Sign in to AgentControl
        </CardTitle>
        <CardDescription>See what your AI agents are doing and what needs fixing.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {AUTH_MODE === "dev" && (
          <p className="rounded-md border border-warning-line bg-warning-soft px-3 py-2 text-xs text-warning-fg">
            Development login: no password. Only works when the API runs with AUTH_MODE=dev.
          </p>
        )}
        {misconfigured && (
          <ErrorNotice
            title="Sign-in is not configured"
            error={new Error("Set NEXT_PUBLIC_FIREBASE_API_KEY, _AUTH_DOMAIN and _PROJECT_ID.")}
          />
        )}
        <form onSubmit={onSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@company.com"
            />
          </div>
          {AUTH_MODE === "firebase" && (
            <div className="space-y-1.5">
              <Label htmlFor="password">Password</Label>
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>
          )}
          {error ? <ErrorNotice error={error} title="Couldn't sign in" /> : null}
          <Button type="submit" size="lg" className="w-full" disabled={!!busy || misconfigured}>
            {busy === "resume" ? "Checking session…" : busy === "form" ? "Signing in…" : "Sign in"}
          </Button>
        </form>
        {AUTH_MODE === "firebase" && (
          <>
            <div className="flex items-center gap-3 text-xs text-muted-foreground">
              <span className="h-px flex-1 bg-border" />
              or
              <span className="h-px flex-1 bg-border" />
            </div>
            <Button variant="outline" size="lg" className="w-full" onClick={onGoogle} disabled={!!busy || misconfigured}>
              {busy === "google" ? "Opening Google…" : "Continue with Google"}
            </Button>
          </>
        )}
      </CardContent>
    </Card>
  );
}

function firebaseMessage(err: unknown): string {
  const code = (err as { code?: string })?.code ?? "";
  if (code.includes("invalid-credential") || code.includes("wrong-password") || code.includes("user-not-found")) {
    return "Incorrect email or password.";
  }
  if (code.includes("popup-closed")) return "Google sign-in was cancelled.";
  if (code.includes("too-many-requests")) return "Too many attempts. Try again later.";
  return err instanceof Error ? err.message : "Sign-in failed.";
}
