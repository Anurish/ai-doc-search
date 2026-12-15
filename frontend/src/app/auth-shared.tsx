"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import type { AuthOptions } from "@/lib/auth";

export function AuthLayout({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="authPage">
      <section className="authVisual" aria-label="DocuMind">
        <Link href="/" className="authBrand"><span className="brandMark">D</span><strong>DocuMind</strong></Link>
        <div className="authQuote">
          <span>Document intelligence</span>
          <p>Research your documents in one workspace, with answers you can trace back to the source.</p>
        </div>
      </section>
      <section className="authPanel">
        <div className="authCard">
          <h1>{title}</h1>
          {children}
          <footer className="authLegal"><Link href="/privacy">Privacy policy</Link><Link href="/terms">Terms of use</Link></footer>
        </div>
      </section>
    </main>
  );
}

export function PasswordField({
  label = "Password", name = "password", fresh = false, required = true,
}: { label?: string; name?: string; fresh?: boolean; required?: boolean }) {
  const [shown, setShown] = useState(false);
  return (
    <div className="passwordField">
      <label>
        {label}
        <input
          name={name} type={shown ? "text" : "password"} required={required}
          autoComplete={fresh ? "new-password" : "current-password"}
          minLength={fresh ? 12 : 1} maxLength={128}
        />
      </label>
      <button className="passwordToggle" type="button" aria-label={`${shown ? "Hide" : "Show"} ${label.toLowerCase()}`}
        onClick={() => setShown(!shown)}>{shown ? "Hide" : "Show"}</button>
    </div>
  );
}

export function EmailField() {
  return <label>Email<input name="email" autoComplete="username" type="email" maxLength={320} required /></label>;
}

export function useAuthOptions() {
  const [options, setOptions] = useState<AuthOptions | null>(null);
  useEffect(() => {
    let active = true;
    api.get<AuthOptions>("/auth/options")
      .then((value) => { if (active) setOptions(value); })
      .catch(() => { if (active) setOptions({ google: false, email_verification: false, session_minutes: 0 }); });
    return () => { active = false; };
  }, []);
  return options;
}

export function GoogleButton({ disabled = false, onError }: { disabled?: boolean; onError: (value: string) => void }) {
  const options = useAuthOptions();
  const [busy, setBusy] = useState(false);
  async function begin() {
    setBusy(true);
    onError("");
    try {
      const result = await api.post<{ authorization_url: string }>("/auth/google/start");
      window.location.assign(result.authorization_url);
    } catch (error) {
      onError(errorMessage(error));
      setBusy(false);
    }
  }
  return (
    <div className="authAlternative">
      <button className="secondaryButton fullButton" type="button" onClick={begin}
        disabled={!options?.google || busy || disabled}>
        {busy ? "Opening Google…" : "Continue with Google"}
      </button>
      {options && !options.google && <p className="authHint">Google sign-in is currently unavailable.</p>}
    </div>
  );
}

export function useLinkToken() {
  const [token, setToken] = useState<string | null>(null);
  useEffect(() => {
    function readToken() {
      const value = new URLSearchParams(window.location.hash.slice(1)).get("token");
      setToken((previous) => value ?? previous ?? "");
      if (value) window.history.replaceState(null, "", window.location.pathname + window.location.search);
    }
    readToken();
    window.addEventListener("hashchange", readToken);
    return () => window.removeEventListener("hashchange", readToken);
  }, []);
  return token;
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "The request failed. Please try again.";
}

export function AuthFeedback({ error, message }: { error?: string; message?: string }) {
  return <>
    {error && <p role="alert" className="errorMessage">{error}</p>}
    {message && <p role="status" className="authSuccess">{message}</p>}
  </>;
}
