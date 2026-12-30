"use client";

import { useEffect, useRef } from "react";

// Google Identity Services renders Google's own button and hands back an ID token,
// which POST /auth/google verifies against GOOGLE_CLIENT_ID on the API.
// https://developers.google.com/identity/gsi/web/reference/js-reference
interface Gsi {
  accounts: {
    id: {
      initialize(options: {
        client_id: string;
        callback: (response: { credential: string }) => void;
      }): void;
      renderButton(parent: HTMLElement, options: Record<string, string | number>): void;
    };
  };
}

declare global {
  interface Window {
    google?: Gsi;
  }
}

const CLIENT_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ?? "";
// .env.example ships a placeholder: treat it like no client ID, so no button shows.
export const googleSignInEnabled = CLIENT_ID !== "" && !CLIENT_ID.startsWith("replace-with");

const SCRIPT = "https://accounts.google.com/gsi/client";

function loadGsi(): Promise<Gsi> {
  if (window.google?.accounts?.id) return Promise.resolve(window.google);
  return new Promise((resolve, reject) => {
    let script = document.querySelector<HTMLScriptElement>(`script[src="${SCRIPT}"]`);
    if (!script) {
      script = document.createElement("script");
      script.src = SCRIPT;
      script.async = true;
      document.head.appendChild(script);
    }
    script.addEventListener("load", () => (window.google ? resolve(window.google) : reject()), {
      once: true,
    });
    script.addEventListener("error", () => reject(), { once: true });
  });
}

export function GoogleSignIn({
  text,
  onCredential,
  onError,
}: {
  text: "signin_with" | "signup_with" | "continue_with";
  onCredential: (idToken: string) => void;
  onError: (message: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  // Google keeps the first callback it is given, so read the latest handlers through refs.
  const handlers = useRef({ onCredential, onError });
  useEffect(() => {
    handlers.current = { onCredential, onError };
  });

  useEffect(() => {
    if (!googleSignInEnabled) return;
    let cancelled = false;
    loadGsi()
      .then((google) => {
        const el = box.current;
        if (cancelled || !el) return;
        google.accounts.id.initialize({
          client_id: CLIENT_ID,
          callback: ({ credential }) => handlers.current.onCredential(credential),
        });
        google.accounts.id.renderButton(el, {
          type: "standard",
          theme: "outline",
          size: "large",
          text,
          width: Math.min(400, el.offsetWidth || 320),
        });
      })
      .catch(() => {
        if (!cancelled) handlers.current.onError("Google sign-in could not load. Use your mobile number instead.");
      });
    return () => {
      cancelled = true;
    };
  }, [text]);

  if (!googleSignInEnabled) return null;
  return (
    <>
      <div className="flex items-center gap-3 text-xs text-gray-500">
        <span className="h-px flex-1 bg-gray-200" />
        or
        <span className="h-px flex-1 bg-gray-200" />
      </div>
      <div ref={box} className="flex min-h-11 justify-center" />
    </>
  );
}
