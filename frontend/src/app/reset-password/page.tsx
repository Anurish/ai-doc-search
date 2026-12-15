"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { AuthFeedback, AuthLayout, errorMessage, PasswordField, useLinkToken } from "../auth-shared";

export default function ResetPasswordPage() {
  const token = useLinkToken();
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    if (fields.get("password") !== fields.get("confirm")) {
      setError("Passwords must match.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api.post("/auth/password/reset", { token, password: fields.get("password") });
      setDone(true);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return <AuthLayout title="Choose a new password">
    {token && !done && <form onSubmit={submit} className="authForm">
      <PasswordField label="New password" fresh />
      <PasswordField label="Confirm password" name="confirm" fresh />
      <p className="authHint">Use 12 to 128 characters.</p>
      <button className="primaryButton" disabled={busy}>{busy ? "Saving…" : "Save new password"}</button>
    </form>}
    <AuthFeedback error={error || (token === "" ? "Open the password reset link from your email." : "")}
      message={done ? "Your password has been reset. Sign in with your new password." : ""} />
    <div className="authFormLinks"><Link href="/login">Back to sign in</Link><Link href="/forgot-password">Request a new link</Link></div>
  </AuthLayout>;
}
