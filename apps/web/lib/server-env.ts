export function apiUrl(): string {
  const v = process.env.API_URL;
  if (!v) throw new Error("API_URL is not configured");
  return v.replace(/\/+$/, "");
}

export function authMode(): "dev" | "firebase" {
  return process.env.NEXT_PUBLIC_AUTH_MODE === "firebase" ? "firebase" : "dev";
}

export function cookieSecure(): boolean {
  return process.env.NODE_ENV === "production" && process.env.COOKIE_SECURE !== "false";
}
