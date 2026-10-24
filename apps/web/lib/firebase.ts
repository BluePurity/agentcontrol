"use client";

/**
 * Lazy Firebase Auth wrapper. The Firebase SDK is only downloaded when
 * NEXT_PUBLIC_AUTH_MODE=firebase and a sign-in feature is actually used,
 * so dev mode works with no Firebase config.
 */
import type { Auth, User } from "@firebase/auth";

export const AUTH_MODE: "dev" | "firebase" = process.env.NEXT_PUBLIC_AUTH_MODE === "firebase" ? "firebase" : "dev";

const config = {
  apiKey: process.env.NEXT_PUBLIC_FIREBASE_API_KEY,
  authDomain: process.env.NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN,
  projectId: process.env.NEXT_PUBLIC_FIREBASE_PROJECT_ID,
};

/** Show "Continue with Google" only when the Google provider is enabled in Identity Platform. */
export const GOOGLE_SIGN_IN_ENABLED = process.env.NEXT_PUBLIC_FIREBASE_GOOGLE_ENABLED === "true";

export function firebaseConfigured(): boolean {
  return Boolean(config.apiKey && config.authDomain && config.projectId);
}

let authPromise: Promise<{ auth: Auth; mod: typeof import("@firebase/auth") }> | null = null;

export function loadAuth() {
  if (!firebaseConfigured()) return Promise.reject(new Error("Firebase is not configured (NEXT_PUBLIC_FIREBASE_*)"));
  authPromise ??= (async () => {
    const [{ initializeApp, getApps }, mod] = await Promise.all([import("@firebase/app"), import("@firebase/auth")]);
    const app = getApps()[0] ?? initializeApp(config);
    const auth = mod.getAuth(app);
    await auth.authStateReady();
    return { auth, mod };
  })();
  return authPromise;
}

/** Exchange the current Firebase ID token for the HttpOnly session cookie. */
export async function postIdToken(user: User, forceRefresh = false): Promise<Response> {
  const idToken = await user.getIdToken(forceRefresh);
  return fetch("/api/session", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ idToken }),
    credentials: "same-origin",
  });
}

export async function signInWithEmail(email: string, password: string): Promise<User> {
  const { auth, mod } = await loadAuth();
  const cred = await mod.signInWithEmailAndPassword(auth, email, password);
  return cred.user;
}

/** Create an email/password account and send a verification e-mail (needed to accept invites). */
export async function signUpWithEmail(email: string, password: string): Promise<User> {
  const { auth, mod } = await loadAuth();
  const cred = await mod.createUserWithEmailAndPassword(auth, email, password);
  await mod.sendEmailVerification(cred.user).catch(() => undefined);
  return cred.user;
}

export async function sendPasswordReset(email: string): Promise<void> {
  const { auth, mod } = await loadAuth();
  await mod.sendPasswordResetEmail(auth, email);
}

export async function signInWithGoogle(): Promise<User> {
  const { auth, mod } = await loadAuth();
  const cred = await mod.signInWithPopup(auth, new mod.GoogleAuthProvider());
  return cred.user;
}

/** Re-post the token whenever Firebase rotates it (about hourly). Returns an unsubscribe fn. */
export async function watchIdToken(onUser: (user: User | null) => void): Promise<() => void> {
  const { auth, mod } = await loadAuth();
  return mod.onIdTokenChanged(auth, onUser);
}

export async function currentFirebaseUser(): Promise<User | null> {
  const { auth } = await loadAuth();
  return auth.currentUser;
}

export async function firebaseSignOut(): Promise<void> {
  if (AUTH_MODE !== "firebase" || !firebaseConfigured()) return;
  const { auth, mod } = await loadAuth();
  await mod.signOut(auth);
}
