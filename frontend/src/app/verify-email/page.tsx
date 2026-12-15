"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { AuthFeedback, AuthLayout, EmailField, errorMessage, PasswordField, useAuthOptions, useLinkToken } from "../auth-shared";

export default function VerifyEmailPage() {
  const token = useLinkToken();
  const options = useAuthOptions();
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>, verify: boolean) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    setMessage("");
    try {
      if (verify) {
        await api.post("/auth/verification/confirm", { token, password: fields.get("password") || null });
        setDone(true);
        setMessage("Your email is verified. You can sign in.");
      } else {
        await api.post("/auth/verification/resend", { email: fields.get("email") });
        setMessage("If the address is eligible, you’ll receive a verification link.");
      }
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return <AuthLayout title="Verify your email">
    {token && !done && <form className="authForm" onSubmit={(event) => submit(event, true)}>
      <p className="authHint">Enter the password you used to register. If you registered with Google, verify from the browser where you started Google sign-in.</p>
      <PasswordField required={false} />
      <button className="primaryButton" disabled={busy}>{busy ? "Verifying…" : "Verify email"}</button>
    </form>}
    {!done && <form className="authForm" onSubmit={(event) => submit(event, false)}>
      <EmailField />
      <button className="secondaryButton" disabled={busy || !options?.email_verification}>Resend verification email</button>
    </form>}
    <AuthFeedback error={error || (options && !options.email_verification && !token ? "Email verification is currently unavailable." : "")}
      message={message} />
    <p className="authSwitch"><Link href="/login">Back to sign in</Link></p>
  </AuthLayout>;
}
