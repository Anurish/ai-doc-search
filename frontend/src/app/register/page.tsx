"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useRef, useState } from "react";
import { useAuth } from "@/lib/auth";

export default function RegisterPage() {
  const router = useRouter();
  const { register, login } = useAuth();
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const [created, setCreated] = useState(false);
  const submitting = useRef(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (submitting.current || created) return;
    submitting.current = true;
    setError("");
    setLoading(true);
    try {
      await register(email, displayName, password);
      setCreated(true);
      try {
        await login(email, password);
        router.replace("/app");
      } catch {
        setError("Your account was created. Use the Sign in link to try again.");
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to create account");
    } finally {
      submitting.current = false;
      setLoading(false);
    }
  }

  return (
    <main className="authPage">
      <section className="authVisual">
        <div className="authBrand"><span className="brandMark">D</span><strong>DocuMind</strong></div>
        <div className="authQuote">
          <span>Secure knowledge workspace</span>
          <h1>Create an account for your team.</h1>
          <p>Upload documents, create workspaces, and keep answers grounded in source evidence.</p>
        </div>
      </section>
      <section className="authPanel">
        <div className="authCard">
          <div><p className="eyebrow">Get started</p><h2>Create your account</h2></div>
          <form onSubmit={submit} className="authForm">
            <label>Full name<input name="name" autoComplete="name" value={displayName} onChange={(event) => setDisplayName(event.target.value)} placeholder="Jane Smith" required /></label>
            <label>Email<input name="email" autoComplete="username" type="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@company.com" required /></label>
            <label>Password<input name="password" autoComplete="new-password" type="password" minLength={12} value={password} onChange={(event) => setPassword(event.target.value)} placeholder="At least 12 characters" required /></label>
            {error && <div className="errorMessage" role="alert">{error}</div>}
            <button className="primaryButton" type="submit" disabled={loading || created}>{loading ? "Creating…" : "Create account"}</button>
          </form>
          <p className="authSwitch">Already have an account? <Link href="/login">Sign in</Link></p>
        </div>
      </section>
    </main>
  );
}
