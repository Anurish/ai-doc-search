"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { useAuth, withSessionWrite, type User } from "@/lib/auth";
import { AuthFeedback, AuthLayout, errorMessage, googleCallbackMessage, PasswordField, useAuthOptions, useLinkToken } from "../auth-shared";

type Action = "profile" | "password" | "google" | "deletion-email" | "delete";

export default function AccountPage() {
  const { user, loading, setCurrentUser } = useAuth();
  const options = useAuthOptions();
  const token = useLinkToken();
  const router = useRouter();
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState<Action | null>(null);

  useEffect(() => {
    const google = new URLSearchParams(window.location.search).get("google");
    if (google === "linked") setMessage("Google was linked to your account.");
    else setError(googleCallbackMessage(google, true));
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>, action: Action) {
    event.preventDefault();
    if (pending) return;
    const form = event.currentTarget;
    const fields = new FormData(form);
    const password = fields.get("password");
    setPending(action);
    setError("");
    setMessage("");
    try {
      switch (action) {
        case "profile":
          setCurrentUser(await api.put<User>("/auth/me", { display_name: fields.get("name") }));
          setMessage("Profile updated.");
          break;
        case "password":
          if (fields.get("new_password") !== fields.get("confirm")) throw new Error("New passwords must match.");
          await withSessionWrite(() => api.post("/auth/password/change", { password, new_password: fields.get("new_password") }));
          form.reset();
          setMessage("Password updated. Other sessions have been revoked.");
          break;
        case "google": {
          const result = await withSessionWrite(() =>
            api.post<{ authorization_url: string }>("/auth/google/link", { password }));
          window.location.assign(result.authorization_url);
          break;
        }
        case "deletion-email":
          await api.post("/auth/account/deletion-email");
          setMessage("Open the confirmation link in your email in this signed-in browser.");
          break;
        case "delete":
          await withSessionWrite(() => api.post("/auth/account/delete", {
            confirmation: fields.get("confirmation"), password, token: token || null,
          }));
          setCurrentUser(null);
          router.replace("/login");
          break;
      }
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setPending(null);
    }
  }

  if (loading || !user) return <AuthLayout title="Account settings">
    {loading ? <p role="status">Loading account…</p> : <p><Link href="/login">Sign in</Link> to manage your account.</p>}
  </AuthLayout>;

  const hasPassword = user.has_password !== false;
  return <AuthLayout title="Account settings">
    <p className="authFormLinks"><Link href="/app">Back to workspace</Link></p>
    <AuthFeedback error={error} message={message} />
    <section id="google-sign-in" className="authSection">
      <h2>Google sign-in</h2>
      {user.google_linked ? <p>Google is linked to this account.</p> : !options ?
        <p role="status">Checking Google sign-in availability…</p> : !options.google ?
        <p className="authHint">Google sign-in is currently unavailable.</p> : !hasPassword ?
        <p><Link href="/forgot-password">Set a password by email</Link> before linking Google.</p> :
        <form className="authForm" onSubmit={(event) => submit(event, "google")}>
          <p className="authHint">Confirm your DocuMind password, then choose the Google account for {user.email}.</p>
          <PasswordField label="Password for linking Google" />
          <button className="secondaryButton" disabled={pending !== null}>{pending === "google" ? "Opening Google…" : "Link Google"}</button>
        </form>}
    </section>
    <section className="authSection">
      <h2>Profile</h2>
      <p>{user.email}</p>
      {user.email_verified_at ? <p className="authHint">Email verified</p> :
        <p className="authHint"><Link href="/verify-email">Verify email</Link></p>}
      <form className="authForm" onSubmit={(event) => submit(event, "profile")}>
        <label>Display name<input name="name" defaultValue={user.display_name} autoComplete="name" maxLength={100} required /></label>
        <button className="secondaryButton" disabled={pending !== null}>{pending === "profile" ? "Saving…" : "Save profile"}</button>
      </form>
    </section>
    <section className="authSection">
      <h2>Password</h2>
      {hasPassword ? <form className="authForm" onSubmit={(event) => submit(event, "password")}>
        <PasswordField label="Current password" />
        <PasswordField label="New password" name="new_password" fresh />
        <PasswordField label="Confirm new password" name="confirm" fresh />
        <p className="authHint">Use 12 to 128 characters.</p>
        <button className="secondaryButton" disabled={pending !== null}>{pending === "password" ? "Saving…" : "Change password"}</button>
      </form> : <p><Link href="/forgot-password">Set a password by email</Link></p>}
    </section>
    <section className="authSection">
      <h2>Delete account</h2>
      <p className="authHint">Deletion is permanent. Delete your uploaded documents first. A shared organization must have another active owner.</p>
      {!hasPassword && !token ?
        <form className="authForm" onSubmit={(event) => submit(event, "deletion-email")}>
          <button className="secondaryButton" disabled={pending !== null || !options?.email_verification}>
            {pending === "deletion-email" ? "Requesting email…" : "Email deletion confirmation"}
          </button>
          {options && !options.email_verification && <p className="authHint">Account email is currently unavailable.</p>}
        </form> :
        <form className="authForm" onSubmit={(event) => submit(event, "delete")}>
          {hasPassword && <PasswordField label="Password for account deletion" />}
          <label>Type DELETE to confirm<input name="confirmation" required pattern="DELETE" autoComplete="off" /></label>
          <button className="dangerButton" disabled={pending !== null}>{pending === "delete" ? "Deleting…" : "Delete account"}</button>
        </form>}
    </section>
  </AuthLayout>;
}
