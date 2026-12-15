import Link from "next/link";

export default function TermsPage() {
  return <main className="legalPage">
    <Link href="/login">Back to sign in</Link>
    <h1>Terms of use</h1>
    <p>Use DocuMind only with accounts, workspaces, and documents you are authorized to access. Keep your sign-in credentials private and report suspected unauthorized access to the operator of your deployment.</p>
    <p>Upload and share documents only when you have the rights and permissions to do so. When you approve a cloud research request, review the selected provider and the data categories shown in the approval dialog.</p>
    <p>DocuMind can make mistakes when extracting information or generating answers. Check the cited documents before relying on an answer, especially for important decisions.</p>
    <p>Contact your deployment operator for service availability, support, and any organization-specific terms.</p>
  </main>;
}
