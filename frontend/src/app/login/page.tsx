"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useRef, useState } from "react";
import { useAuth } from "@/lib/auth";

export default function LoginPage() {
  const router = useRouter();
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const submitting = useRef(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (submitting.current) return;
    submitting.current = true;
    setError("");
    setLoading(true);
    try {
      await login(email, password);
      router.replace("/app");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to sign in");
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
          <span>Document intelligence</span>
          <h1>Turn every document into reliable insight.</h1>
          <p>Search, compare, extract, and discuss your organization&apos;s knowledge securely.</p>
        </div>
      </section>
      <section className="authPanel">
        <div className="authCard">
          <div><p className="eyebrow">Welcome back</p><h2>Sign in to your workspace</h2></div>
          <form onSubmit={submit} className="authForm">
            <label>Email<input name="email" autoComplete="username" type="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@company.com" required /></label>
            <label>Password<input name="password" autoComplete="current-password" type="password" value={password} onChange={(event) => setPassword(event.target.value)} placeholder="Enter your password" required /></label>
            {error && <div className="errorMessage" role="alert">{error}</div>}
            <button className="primaryButton" type="submit" disabled={loading}>{loading ? "Signing in…" : "Sign in"}</button>
          </form>
          <p className="authSwitch">New to DocuMind? <Link href="/register">Create an account</Link></p>
        </div>
      </section>
    </main>
  );
}
