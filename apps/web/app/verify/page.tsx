"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  ApiError,
  LivenessResult,
  completeLiveness,
  getVerificationStatus,
  giveBiometricConsent,
  startLiveness,
} from "@/lib/api-client";

type Phase = "loading" | "consent" | "camera" | "result";

function sleep(ms: number) {
  return new Promise<void>((resolve) => setTimeout(resolve, ms));
}

function formatPrompt(prompt: string) {
  const text = prompt.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export default function VerifyPage() {
  const [phase, setPhase] = useState<Phase>("loading");
  const [error, setError] = useState<string | null>(null);
  const [consenting, setConsenting] = useState(false);

  const [cameraError, setCameraError] = useState<string | null>(null);
  const [cameraAttempt, setCameraAttempt] = useState(0);
  const [cameraReady, setCameraReady] = useState(false);
  const [currentPrompt, setCurrentPrompt] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const [result, setResult] = useState<LivenessResult | null>(null);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const status = await getVerificationStatus();
        if (
          status.liveness_status === "verified" ||
          status.verification_level === "liveness_verified"
        ) {
          setResult({
            status: "verified",
            retries_left: null,
            message: "Your identity is already verified.",
          });
          setPhase("result");
        } else if (status.consent_given) {
          setPhase("camera");
        } else {
          setPhase("consent");
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load verification status.");
        setPhase("consent");
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (phase !== "camera") return;
    let cancelled = false;
    setCameraError(null);
    setCameraReady(false);
    (async () => {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ video: true });
        if (cancelled) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
        }
        setCameraReady(true);
      } catch {
        if (!cancelled) {
          setCameraError(
            "We couldn't access your camera. This check needs a live camera — uploads are not accepted. Please allow camera access in your browser settings and try again."
          );
        }
      }
    })();
    return () => {
      cancelled = true;
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((track) => track.stop());
        streamRef.current = null;
      }
      if (videoRef.current) {
        videoRef.current.srcObject = null;
      }
    };
  }, [phase, cameraAttempt]);

  async function handleConsent() {
    setConsenting(true);
    setError(null);
    try {
      await giveBiometricConsent();
      setPhase("camera");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to record consent.");
    } finally {
      setConsenting(false);
    }
  }

  function captureFrame(): Promise<Blob> {
    return new Promise((resolve, reject) => {
      const video = videoRef.current;
      if (!video || video.videoWidth === 0) {
        reject(new Error("Camera is not ready yet."));
        return;
      }
      const canvas = document.createElement("canvas");
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      const ctx = canvas.getContext("2d");
      if (!ctx) {
        reject(new Error("Could not capture a frame."));
        return;
      }
      ctx.drawImage(video, 0, 0);
      canvas.toBlob(
        (blob) => (blob ? resolve(blob) : reject(new Error("Could not capture a frame."))),
        "image/jpeg",
        0.85
      );
    });
  }

  async function runChallenge() {
    setError(null);
    setRunning(true);
    try {
      const challenge = await startLiveness();
      const frames: Blob[] = [];
      for (const prompt of challenge.prompts) {
        setCurrentPrompt(prompt);
        await sleep(1500);
        frames.push(await captureFrame());
      }
      setCurrentPrompt(null);
      setSubmitting(true);
      const livenessResult = await completeLiveness(challenge.challenge_id, frames);
      setResult(livenessResult);
      setPhase("result");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setResult({
          status: "verified",
          retries_left: null,
          message: "Your identity is already verified.",
        });
        setPhase("result");
      } else if (err instanceof ApiError && err.status === 403) {
        setPhase("consent");
        setError("We need your consent before running the check.");
      } else {
        setError(err instanceof Error ? err.message : "Liveness check failed. Please try again.");
      }
    } finally {
      setRunning(false);
      setSubmitting(false);
      setCurrentPrompt(null);
    }
  }

  function handleRetry() {
    setResult(null);
    setError(null);
    setPhase("camera");
  }

  if (phase === "loading") {
    return <main className="mx-auto max-w-2xl px-6 py-10">Loading...</main>;
  }

  return (
    <main className="mx-auto max-w-2xl px-6 py-10 flex flex-col gap-6">
      <h1 className="text-2xl font-semibold">Verify your identity</h1>

      {error && <p className="text-sm text-red-600">{error}</p>}

      {phase === "consent" && (
        <section className="flex flex-col gap-4">
          <div className="rounded-md border border-gray-200 p-4 flex flex-col gap-3 text-sm text-gray-700">
            <h2 className="text-lg font-medium text-gray-900">
              Consent to biometric verification
            </h2>
            <p>
              To confirm you are a real person and prevent duplicate accounts, we run a short
              live camera check. Before you agree, here is exactly what happens with your data:
            </p>
            <ul className="list-disc pl-5 flex flex-col gap-1">
              <li>
                <span className="font-medium">What we collect:</span> a few short camera frames
                (selfies) captured live during the check — you follow simple prompts like
                blinking or turning your head.
              </li>
              <li>
                <span className="font-medium">Selfie retention:</span> the captured selfie images
                are kept for 90 days and then automatically deleted.
              </li>
              <li>
                <span className="font-medium">What we keep:</span> a numeric face template
                (embedding) derived from your selfie is retained to prevent duplicate accounts.
                It cannot be turned back into your photo.
              </li>
              <li>
                <span className="font-medium">Withdrawing consent:</span> you can withdraw your
                consent at any time by contacting support, and your biometric data will be
                deleted along with your account data.
              </li>
            </ul>
            <p>
              This is a separate, explicit consent for biometric processing under India&apos;s
              DPDP Act. We never use your face data for anything other than verification and
              duplicate-account prevention.
            </p>
          </div>
          <button
            type="button"
            disabled={consenting}
            onClick={handleConsent}
            className="self-start rounded-md bg-gray-900 px-5 py-2 text-white disabled:opacity-50"
          >
            {consenting ? "Saving..." : "I agree — continue to camera"}
          </button>
        </section>
      )}

      {phase === "camera" && (
        <section className="flex flex-col gap-4">
          <p className="text-sm text-gray-600">
            Position your face in the frame and follow the prompts. The check takes a few
            seconds — frames are captured live from your camera only.
          </p>

          {cameraError ? (
            <div className="rounded-md border border-red-200 bg-red-50 p-4 flex flex-col gap-3">
              <p className="text-sm text-red-600">{cameraError}</p>
              <button
                type="button"
                onClick={() => setCameraAttempt((n) => n + 1)}
                className="self-start rounded-md bg-gray-900 px-5 py-2 text-white"
              >
                Try camera again
              </button>
            </div>
          ) : (
            <>
              <div className="relative overflow-hidden rounded-md border border-gray-200 bg-gray-900">
                <video
                  ref={videoRef}
                  autoPlay
                  playsInline
                  muted
                  className="h-auto w-full"
                />
                {currentPrompt && (
                  <div className="absolute inset-x-0 bottom-0 bg-gray-900/70 py-3 text-center">
                    <p className="text-xl font-semibold text-white">
                      {formatPrompt(currentPrompt)}
                    </p>
                  </div>
                )}
              </div>
              {submitting ? (
                <p className="text-sm text-gray-600">Checking your frames...</p>
              ) : (
                <button
                  type="button"
                  disabled={!cameraReady || running}
                  onClick={runChallenge}
                  className="self-start rounded-md bg-gray-900 px-5 py-2 text-white disabled:opacity-50"
                >
                  {running ? "Follow the prompts..." : "Start liveness check"}
                </button>
              )}
            </>
          )}
        </section>
      )}

      {phase === "result" && result && (
        <section className="flex flex-col gap-4">
          {result.status === "verified" && (
            <div className="rounded-md border border-green-200 bg-green-50 p-4 flex flex-col gap-2">
              <div>
                <span className="rounded bg-green-100 px-2 py-0.5 text-xs text-green-700">
                  Verified
                </span>
              </div>
              <p className="text-sm text-gray-700">
                {result.message || "Your identity has been verified."}
              </p>
              <Link href="/profile" className="text-sm text-gray-900 underline">
                Back to your profile
              </Link>
            </div>
          )}

          {result.status === "failed" && (
            <div className="rounded-md border border-amber-200 bg-amber-50 p-4 flex flex-col gap-2">
              <p className="font-medium text-amber-700">Check didn&apos;t pass</p>
              <p className="text-sm text-gray-700">{result.message}</p>
              {result.retries_left != null && (
                <p className="text-sm text-gray-600">
                  {result.retries_left}{" "}
                  {result.retries_left === 1 ? "retry" : "retries"} left.
                </p>
              )}
              <button
                type="button"
                onClick={handleRetry}
                className="self-start rounded-md bg-gray-900 px-5 py-2 text-white"
              >
                Try again
              </button>
            </div>
          )}

          {result.status === "blocked" && (
            <div className="rounded-md border border-red-200 bg-red-50 p-4 flex flex-col gap-2">
              <p className="font-medium text-red-600">Verification blocked</p>
              <p className="text-sm text-red-600">{result.message}</p>
            </div>
          )}

          {result.status === "manual_review" && (
            <div className="rounded-md border border-amber-200 bg-amber-50 p-4 flex flex-col gap-2">
              <p className="font-medium text-amber-700">Under review</p>
              <p className="text-sm text-gray-700">
                {result.message ||
                  "We couldn't verify you automatically. Our team will review your check and update your account."}
              </p>
              <Link href="/profile" className="text-sm text-gray-900 underline">
                Back to your profile
              </Link>
            </div>
          )}
        </section>
      )}
    </main>
  );
}
