"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { AuthFeedback, AuthLayout, EmailField, errorMessage, useAuthOptions } from "../auth-shared";

export default function ForgotPasswordPage() {
  const options = useAuthOptions();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sent, setSent] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = new FormData(event.currentTarget).get("email");
    setBusy(true);
    setError("");
    setSent(false);
    try {
      await api.post("/auth/password/forgot", { email });
      setSent(true);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return <AuthLayout title="Reset your password">
    <form className="authForm" onSubmit={submit}>
      <EmailField />
      <AuthFeedback
        error={error || (options && !options.email_verification ? "Password recovery is currently unavailable." : "")}
        message={sent ? "If the account can be recovered, you’ll receive a password reset link." : ""}
      />
      <button className="primaryButton" disabled={busy || !options?.email_verification}>
        {busy ? "Requesting link…" : "Send reset link"}
      </button>
    </form>
    <p className="authSwitch"><Link href="/login">Back to sign in</Link></p>
  </AuthLayout>;
}
