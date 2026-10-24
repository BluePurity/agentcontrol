"use client";

import { useEffect } from "react";
import { AUTH_MODE, firebaseSignOut, postIdToken, watchIdToken } from "@/lib/firebase";

export async function logout(): Promise<void> {
  try {
    await fetch("/api/session", { method: "DELETE", credentials: "same-origin" });
  } finally {
    try {
      await firebaseSignOut();
    } catch {
      // ignore: cookie is already cleared
    }
    // Full reload on purpose: drops every cached response from the signed-out session.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.assign("/login");
  }
}

/** Firebase mode: keep the session cookie in step with Firebase's hourly ID-token rotation. */
export function FirebaseSessionSync() {
  useEffect(() => {
    if (AUTH_MODE !== "firebase") return;
    let unsub: (() => void) | undefined;
    let cancelled = false;
    watchIdToken((user) => {
      if (user) void postIdToken(user).catch(() => undefined);
    })
      .then((u) => {
        if (cancelled) u();
        else unsub = u;
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
      unsub?.();
    };
  }, []);
  return null;
}
