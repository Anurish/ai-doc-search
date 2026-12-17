"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useAuth } from "@/lib/auth";
import { AuthFeedback, AuthLayout, EmailField, errorMessage, GoogleButton, googleCallbackMessage, PasswordField, useGoogleCallbackOutcome } from "../auth-shared";

export default function LoginPage() {
  const router = useRouter();
  const { login } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const googleOutcome = useGoogleCallbackOutcome();
  const linkAfterLogin = googleOutcome === "use_password";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading) return;
    const fields = new FormData(event.currentTarget);
    setError("");
    setLoading(true);
    try {
      await login(String(fields.get("email")), String(fields.get("password")));
      router.replace(linkAfterLogin ? "/account#google-sign-in" : "/app");
    } catch (caught) {
      setError(errorMessage(caught));
      setLoading(false);
    }
  }

  return (
    <AuthLayout title="Sign in to DocuMind">
      <GoogleButton onError={setError} disabled={loading} />
      <form onSubmit={submit} className="authForm" aria-label="Email sign in">
        <EmailField />
        <PasswordField />
        <div className="authFormLinks"><Link href="/forgot-password">Forgot password?</Link><Link href="/verify-email">Verify email</Link></div>
        <AuthFeedback error={error ?? googleCallbackMessage(googleOutcome)} />
        <button className="primaryButton" type="submit" disabled={loading}>
          {loading ? "Signing in…" : linkAfterLogin ? "Sign in and link Google" : "Sign in"}
        </button>
      </form>
      <p className="authSwitch">New to DocuMind? <Link href="/register">Create an account</Link></p>
    </AuthLayout>
  );
}
