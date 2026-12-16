"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { api, ApiError } from "@/lib/api";
import { AuthFeedback, AuthLayout, EmailField, errorMessage, useAuthOptions, useLinkToken } from "../auth-shared";

export default function VerifyEmailPage() {
  const token = useLinkToken({ retainFragment: true });
  const options = useAuthOptions();
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [verifiedToken, setVerifiedToken] = useState<string | null>(null);
  const done = Boolean(token && token === verifiedToken);

  async function submit(event: FormEvent<HTMLFormElement>, verify: boolean) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    setMessage("");
    try {
      if (verify) {
        await api.post("/auth/verification/confirm", { token });
        setVerifiedToken(token);
        window.history.replaceState(null, "", window.location.pathname + window.location.search);
      } else {
        await api.post("/auth/verification/resend", { email: fields.get("email") });
        setMessage("If the address is eligible, you’ll receive a verification link.");
      }
    } catch (caught) {
      setError(verify && caught instanceof ApiError && caught.status === 422
        ? "This verification link is invalid. Request a new link."
        : errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return <AuthLayout title="Verify your email">
    {token && !done && <form className="authForm" onSubmit={(event) => submit(event, true)}>
      <p className="authHint">Choose Verify email to confirm this address.</p>
      <button className="primaryButton" disabled={busy}>{busy ? "Verifying…" : "Verify email"}</button>
    </form>}
    {!done && <form className="authForm" onSubmit={(event) => submit(event, false)}>
      <EmailField />
      <button className="secondaryButton" disabled={busy || !options?.email_verification}>Resend verification email</button>
    </form>}
    <AuthFeedback error={error || (options && !options.email_verification && !token ? "Email verification is currently unavailable." : "")}
      message={done ? "Email verified successfully" : message} />
    {done ? <Link href="/login" className="primaryButton">Sign In</Link>
      : <p className="authSwitch"><Link href="/login">Back to sign in</Link></p>}
  </AuthLayout>;
}
