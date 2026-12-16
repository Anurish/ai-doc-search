"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useAuth } from "@/lib/auth";
import { AuthFeedback, AuthLayout, EmailField, errorMessage, GoogleButton, PasswordField } from "../auth-shared";

export default function RegisterPage() {
  const router = useRouter();
  const { register, login } = useAuth();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [verificationPending, setVerificationPending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading) return;
    const fields = new FormData(event.currentTarget);
    const email = String(fields.get("email"));
    const password = String(fields.get("password"));
    if (password !== fields.get("confirm")) {
      setError("Passwords must match.");
      return;
    }
    setError("");
    setLoading(true);
    try {
      const account = await register(email, String(fields.get("name")), password);
      if (account === null) {
        setVerificationPending(true);
      } else {
        await login(email, password);
        router.replace("/app");
      }
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthLayout title={verificationPending ? "Check your email" : "Create your DocuMind account"}>
      {verificationPending ? <>
        <AuthFeedback message="If registration can proceed, you’ll receive a verification link. Open it in this browser and choose Verify email." />
        <p className="authSwitch"><Link href="/verify-email">Resend verification email</Link></p>
      </> : <>
        <GoogleButton onError={setError} disabled={loading} />
        <form onSubmit={submit} className="authForm">
          <label>Full name<input name="name" autoComplete="name" maxLength={100} required /></label>
          <EmailField />
          <PasswordField fresh />
          <PasswordField label="Confirm password" name="confirm" fresh />
          <p className="authHint">Use 12 to 128 characters.</p>
          <AuthFeedback error={error} />
          <button className="primaryButton" type="submit" disabled={loading}>{loading ? "Creating account…" : "Create account"}</button>
        </form>
      </>}
      <p className="authSwitch">Already have an account? <Link href="/login">Sign in</Link></p>
    </AuthLayout>
  );
}
