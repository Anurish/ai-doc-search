import Link from "next/link";

export default function PrivacyPage() {
  return <main className="legalPage">
    <Link href="/login">Back to sign in</Link>
    <h1>Privacy policy</h1>
    <p>DocuMind stores your email address, display name, account settings, workspace membership, uploaded files, and conversation history to operate your workspace. It stores a password hash for password accounts and uses a session cookie to keep you signed in.</p>
    <p>If you use Google sign-in, DocuMind receives your Google account identifier and email information. It uses these to authenticate you and associate Google sign-in with your account. Google sign-in requests no Gmail or Drive access. When account email is enabled, the configured mail relay receives your address and verification or recovery message for delivery.</p>
    <p>When a research request uses a cloud AI provider, DocuMind presents the provider and the data categories it proposes to send and asks for your approval for that request. Workspace access controls and the documents you select determine which material the application can use.</p>
    <p>You can update your display name, delete documents you uploaded, and delete your account in account settings. Account deletion removes your identity and conversation history from the active application. Security records and backups follow your deployment operator’s retention policy.</p>
    <p>Contact the operator of your DocuMind deployment for privacy inquiries and deployment-specific retention details.</p>
  </main>;
}
