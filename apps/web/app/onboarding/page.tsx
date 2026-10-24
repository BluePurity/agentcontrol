import type { Metadata } from "next";
import { Suspense } from "react";
import { Onboarding } from "./onboarding";

export const metadata: Metadata = { title: "Get started" };
export const dynamic = "force-dynamic";

export default function OnboardingPage() {
  // The URL the SDK should send events to (not secret). SDK_API_URL overrides when the
  // dashboard reaches the API over an internal address.
  const sdkApiUrl = process.env.SDK_API_URL || process.env.API_URL || "http://localhost:8000";
  return (
    <Suspense>
      <Onboarding sdkApiUrl={sdkApiUrl} />
    </Suspense>
  );
}
