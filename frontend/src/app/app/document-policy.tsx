import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import type { DocumentItem, PolicyMetadata } from "@/lib/types";

export function DocumentPolicy({ path, documents, onSaved, selected }: {
  path: string;
  selected: string;
  documents: DocumentItem[];
  onSaved: (document: DocumentItem) => void;
}) {
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState("");
  const document = documents.find((item) => item.id === selected);
  const previous = document?.policy_metadata;

  const [family, setFamily] = useState(previous?.document_family_id ?? "");
  const history = documents.filter(item => family && item.policy_metadata?.document_family_id === family)
    .sort((a,b) => (b.policy_metadata?.valid_from ?? "").localeCompare(a.policy_metadata?.valid_from ?? ""));

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!document || saving) return;
    const data = new FormData(event.currentTarget);
    const field = (key: string) => String(data.get(key) ?? "").trim() || null;
    const metadata: PolicyMetadata = {
      document_family_id: family || null,
      version: field("version"),
      valid_from: field("valid_from"),
      valid_to: field("valid_to"),
      published_at: field("published_at"),
      open_ended: data.has("open_ended"),
      supersedes_id: field("supersedes_id"),
      status: field("status") ?? "unknown",
      applicable_scope: field("applicable_scope"),
      verified: data.has("verified"),
    };
    setSaving(true);
    setNotice("");
    try {
      const saved = await api.put<DocumentItem>(`${path}/documents/${document.id}/policy-metadata`, metadata);
      onSaved(saved);
      setNotice("Policy metadata saved.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Policy metadata could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  return <section>
    <h3>Policy versions and validity</h3>
    {history.length > 0 && <details><summary>Version history ({history.length})</summary>
      {history.map(item => <p key={item.id}>{item.policy_metadata?.version} · {item.original_filename} · {item.policy_metadata?.valid_from ?? "Unknown"} – {item.policy_metadata?.valid_to ?? (item.policy_metadata?.open_ended ? "Open" : "Unknown")}</p>)}
    </details>}
    {document && <form key={document.id} className="compactForm" onSubmit={save}>
      <label>Document family ID <input list="families" value={family} onChange={(event) => setFamily(event.target.value)} /></label>
      <datalist id="families">{documents.map(item => item.policy_metadata?.document_family_id && <option key={item.id} value={item.policy_metadata.document_family_id}>{item.original_filename}</option>)}</datalist>
      <button className="secondaryButton" type="button" onClick={() => setFamily(crypto.randomUUID())}>Create family ID</button>
      <label>Version <input name="version" maxLength={80} defaultValue={previous?.version ?? ""} /></label>
      <label>Valid from (inclusive) <input type="date" name="valid_from" defaultValue={previous?.valid_from ?? ""} /></label>
      <label>Valid to (exclusive) <input type="date" name="valid_to" defaultValue={previous?.valid_to ?? ""} /></label>
      <label><input type="checkbox" name="open_ended" defaultChecked={previous?.open_ended ?? false} /> Confirmed open-ended</label>
      <label>Published on <input type="date" name="published_at" defaultValue={previous?.published_at ?? ""} /></label>
      <label>Supersedes <select name="supersedes_id" key={family} defaultValue={previous?.supersedes_id ?? ""}>
        <option value="">None</option>
        {documents.filter((item) => item.id !== document.id && item.policy_metadata?.document_family_id === family)
          .map((item) => <option key={item.id} value={item.id}>{item.original_filename}</option>)}
      </select></label>
      <label>Policy status <select name="status" defaultValue={previous?.status ?? "unknown"}>
        <option value="unknown">Unknown</option><option value="draft">Draft</option>
        <option value="published">Published</option><option value="superseded">Superseded</option>
        <option value="withdrawn">Withdrawn</option>
      </select></label>
      <label>Applicable scope <input name="applicable_scope" maxLength={500} defaultValue={previous?.applicable_scope ?? ""} /></label>
      <label><input name="verified" type="checkbox" defaultChecked={previous?.verified ?? false} /> Metadata verified</label>
      <button className="primaryButton" disabled={saving}>Save policy metadata</button>
    </form>}
    {notice && <p role="status">{notice}</p>}
  </section>;
}
