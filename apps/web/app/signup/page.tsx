"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { googleAuth, requestOtp, signIn, verifyOtp, type TokenPair } from "@/lib/api-client";
import { GoogleSignIn } from "@/components/GoogleSignIn";

export default function SignupPage() {
  const router = useRouter();
  const [phone, setPhone] = useState("");
  const [otp, setOtp] = useState("");
  const [step, setStep] = useState<"phone" | "otp">("phone");
  const [error, setError] = useState<string | null>(null);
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

  async function finish(getTokens: () => Promise<TokenPair>, fallback: string) {
    setError(null);
    setLoading(true);
    try {
      router.push(await signIn(await getTokens()));
    } catch (err) {
      setError(err instanceof Error ? err.message : fallback);
    } finally {
      setLoading(false);
    }
  }

  async function handleVerifyOtp(e: React.FormEvent) {
    e.preventDefault();
    await finish(() => verifyOtp(phone, otp), "Invalid OTP.");
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-sm flex-col justify-center gap-6 px-6">
      <h1 className="text-2xl font-semibold">Create your account</h1>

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
          text="signup_with"
          onCredential={(idToken) => void finish(() => googleAuth(idToken), "Google sign-up failed.")}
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

      {error && <p className="text-sm text-red-600">{error}</p>}
    </main>
  );
}
