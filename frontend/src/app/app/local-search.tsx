"use client";

import { FormEvent, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { DocumentItem, PolicyMetadata } from "@/lib/types";

type Source = {
  source_id: string;
  document_id: string;
  document_name: string;
  page: number | null;
  section: string | null;
  text: string;
  policy_metadata?: PolicyMetadata | null;
};
type Section = { id: string; page_number: number | null; section_name: string | null; content: string };

export function LocalSearch({ path, documents }: { path: string; documents: DocumentItem[] }) {
  const [selection, setSelection] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [asOf, setAsOf] = useState("");
  const [matches, setMatches] = useState<Source[]>([]);
  const [preview, setPreview] = useState<Section[]>([]);
  const [previewId, setPreviewId] = useState("");
  const [status, setStatus] = useState("");
  const [searching, setSearching] = useState(false);
  const searchInFlight = useRef(false);
  const request = useRef(0);
  const previewRequest = useRef(0);
  const completed = documents.filter((document) => document.status === "completed");
  const previewDocument = completed.find((document) => document.id === previewId);
  const availableIds = completed.map((document) => document.id);
  const scope = selection.filter((id) => availableIds.includes(id));
  const searchScope = selection.length ? scope : availableIds;

  async function search(event: FormEvent) {
    event.preventDefault();
    if (searchInFlight.current || !query.trim() || !searchScope.length) return;
    searchInFlight.current = true;
    setSearching(true);
    const current = ++request.current;
    setMatches([]);
    setStatus("Searching locally…");
    try {
      const result = await api.post<Source[]>(path + "/search", {
        query: query.trim(),
        document_ids: searchScope,
        as_of: asOf || null,
      });
      if (current !== request.current) return;
      setMatches(result);
      setStatus(result.length ? "" : asOf ? "No passages with known validity on that date." : "No local passages found.");
    } catch (error) {
      if (current === request.current) {
        setStatus(error instanceof Error ? error.message : "Local search unavailable.");
      }
    } finally {
      searchInFlight.current = false;
      setSearching(false);
    }
  }

  async function openPreview(id: string) {
    const current = ++previewRequest.current;
    setPreview([]);
    setPreviewId(id);
    try {
      const sections = await api.get<Section[]>(path + "/documents/" + id + "/extracted");
      if (current === previewRequest.current) setPreview(sections);
    } catch (error) {
      if (current !== previewRequest.current) return;
      setPreviewId("");
      setStatus(error instanceof Error ? error.message : "Document preview unavailable.");
    }
  }

  return (
    <section className="panel compactPanel" aria-label="Local document search">
      <h3>Local document search</h3>
      <form className="compactForm" onSubmit={search}>
        <label>
          Documents to search
          <select multiple value={scope} onChange={(event) => {
            request.current++;
            setSelection(Array.from(event.currentTarget.selectedOptions, (option) => option.value));
            setMatches([]);
            setStatus("");
          }}>
            {completed.map((document) => (
              <option key={document.id} value={document.id}>{document.original_filename}</option>
            ))}
          </select>
        </label>
        <p>With no selection, search all completed documents in this workspace.</p>
        <label>Effective on <input type="date" value={asOf} onChange={(event) => {
          request.current++;
          setAsOf(event.target.value);
          setMatches([]);
          setStatus("");
        }} /></label>
        <input aria-label="Local search query" value={query} maxLength={1000}
          onChange={(event) => {
            request.current++;
            setQuery(event.target.value);
            setMatches([]);
            setStatus("");
          }} />
        <button className="primaryButton" disabled={searching || !query.trim() || !searchScope.length}>
          Search locally
        </button>
      </form>
      {status && <p role="status">{status}</p>}
      <div aria-label="Local search results">
        {matches.filter((match) => searchScope.includes(match.document_id)).map((match) => (
          <article key={match.source_id}>
            <h4>{match.document_name}{match.page ? ` · Page ${match.page}` : ""}
              {match.section ? ` · ${match.section}` : ""}</h4>
            {match.policy_metadata?.version && <p>Version {match.policy_metadata.version}</p>}
            <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{match.text}</p>
          </article>
        ))}
      </div>
      <label>
        Preview document
        <select value={previewDocument?.id ?? ""}
          onChange={(event) => {
            if (event.target.value) void openPreview(event.target.value);
            else {
              previewRequest.current++;
              setPreviewId("");
              setPreview([]);
            }
          }}>
          <option value="">Select a document</option>
          {completed.map((document) => (
            <option key={document.id} value={document.id}>{document.original_filename}</option>
          ))}
        </select>
      </label>
      {previewDocument && (
        <div aria-label="Document preview">
          <h4>{previewDocument.original_filename}</h4>
          {preview.map((section) => (
            <article key={section.id}>
              {(section.page_number || section.section_name) && (
                <h5>{[section.page_number ? `Page ${section.page_number}` : "", section.section_name]
                  .filter(Boolean).join(" · ")}</h5>
              )}
              <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{section.content}</p>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
