"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { ApiError, googleAuth, requestOtp, signIn, verifyOtp, type TokenPair } from "@/lib/api-client";
import { GoogleSignIn } from "@/components/GoogleSignIn";

// OTP is the primary login mechanism (US-1.1) — the same phone+OTP flow used
// for signup also logs an existing user in, since verify_otp on the backend
// creates-or-logs-in by phone number.
export default function LoginPage() {
  const router = useRouter();
  const [phone, setPhone] = useState("");
  const [otp, setOtp] = useState("");
  const [step, setStep] = useState<"phone" | "otp">("phone");
  const [error, setError] = useState<string | null>(null);
  const [limitReason, setLimitReason] = useState<"session" | "device" | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleRequestOtp(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await requestOtp(phone);
      setStep("otp");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setLoading(false);
    }
  }

  // OTP and Google both end in a token pair, and both can hit the session/device limits.
  async function logIn(getTokens: () => Promise<TokenPair>, fallback: string) {
    setError(null);
    setLoading(true);
    setLimitReason(null);
    try {
      router.push(await signIn(await getTokens()));
    } catch (err) {
      if (
        err instanceof ApiError &&
        err.status === 409 &&
        (err.detail === "session_limit_exceeded" || err.detail === "device_limit_exceeded")
      ) {
        // No tokens exist at this point, so the authed re-verification flow
        // isn't available — explain the limit honestly instead.
        setLimitReason(err.detail === "session_limit_exceeded" ? "session" : "device");
      } else {
        setError(err instanceof Error ? err.message : fallback);
      }
    } finally {
      setLoading(false);
    }
  }

  async function handleVerifyOtp(e: React.FormEvent) {
    e.preventDefault();
    await logIn(() => verifyOtp(phone, otp), "Invalid OTP.");
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-sm flex-col justify-center gap-6 px-6">
      <h1 className="text-2xl font-semibold">Log in</h1>

      {step === "phone" && (
        <form onSubmit={handleRequestOtp} className="flex flex-col gap-3">
          <label className="text-sm text-gray-600" htmlFor="phone">
            Mobile number
          </label>
          <input
            id="phone"
            type="tel"
            placeholder="+91XXXXXXXXXX"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            className="rounded-md border border-gray-300 px-3 py-2"
            required
          />
          <button
            type="submit"
            disabled={loading}
            className="rounded-md bg-gray-900 px-4 py-2 text-white disabled:opacity-50"
          >
            {loading ? "Sending..." : "Send OTP"}
          </button>
        </form>
      )}

      {step === "phone" && (
        <GoogleSignIn
          text="continue_with"
          onCredential={(idToken) => void logIn(() => googleAuth(idToken), "Google sign-in failed.")}
          onError={setError}
        />
      )}

      {step === "otp" && (
        <form onSubmit={handleVerifyOtp} className="flex flex-col gap-3">
          <label className="text-sm text-gray-600" htmlFor="otp">
            Enter the 6-digit code sent to {phone}
          </label>
          <input
            id="otp"
            type="text"
            inputMode="numeric"
            value={otp}
            onChange={(e) => setOtp(e.target.value)}
            className="rounded-md border border-gray-300 px-3 py-2"
            required
          />
          <button
            type="submit"
            disabled={loading}
            className="rounded-md bg-gray-900 px-4 py-2 text-white disabled:opacity-50"
          >
            {loading ? "Verifying..." : "Verify & continue"}
          </button>
        </form>
      )}

      {limitReason && (
        <div className="rounded-md border border-gray-200 p-4 flex flex-col gap-2 text-left">
          <p className="font-medium">
            {limitReason === "session"
              ? "Too many active sessions"
              : "Too many devices used recently"}
          </p>
          <p className="text-sm text-gray-600">
            {limitReason === "session"
              ? "Your account is already logged in on the maximum number of devices. Open SkillMatch on one of those devices and log out there, then try logging in here again."
              : "Your account has been used on too many different devices in the last 30 days. Please log in from a device you've used before, or wait before adding a new one."}
          </p>
          <p className="text-sm text-gray-600">
            If you don&apos;t recognise these sessions, contact us at{" "}
            <a href="mailto:support@skillmatch.example" className="underline">
              support@skillmatch.example
            </a>{" "}
            and we&apos;ll help secure your account.
          </p>
        </div>
      )}

      {error && <p className="text-sm text-red-600">{error}</p>}
    </main>
  );
}
