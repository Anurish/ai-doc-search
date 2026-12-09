import { useRef } from "react";
import type { ReactNode } from "react";
import type { ChatMessage, DocumentItem } from "@/lib/types";

type ScopePickerProps = {
  documents: DocumentItem[];
  selected: string[];
  onChange: (ids: string[]) => void;
  disabled: boolean;
};

export function ScopePicker({ documents, selected, onChange, disabled }: ScopePickerProps) {
  const detailsRef = useRef<HTMLDetailsElement>(null);
  const unavailable = selected.filter((id) => !documents.some((doc) => doc.id === id));
  let label = "No documents selected";
  if (selected.length === 1) {
    label = documents.find((doc) => doc.id === selected[0])?.original_filename ?? "Unavailable document";
  } else if (selected.length > 1) {
    label = `${selected.length} selected documents`;
  }

  return (
    <details className="scopePicker" ref={detailsRef}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape" && detailsRef.current) {
          detailsRef.current.open = false;
          detailsRef.current.querySelector("summary")?.focus();
        }
      }}>
      <summary aria-label={`Search in ${label}`} title={label}>
        <span className="scopeLabel">Search in</span>
        <span className="scopeValue">{label}</span>
      </summary>
      <fieldset disabled={disabled} className="scopeOptions">
        <legend>Documents to search</legend>
        <button type="button" className="allSources" onClick={() => onChange([])}>
          No documents selected {selected.length === 0 && <span aria-hidden="true">✓</span>}
        </button>
        {documents.map((doc) => (
          <label key={doc.id}>
            <input type="checkbox" value={doc.id} checked={selected.includes(doc.id)}
              onChange={(event) => onChange(event.target.checked
                ? [...selected, doc.id]
                : selected.filter((id) => id !== doc.id))} />
            <span>{doc.original_filename}</span>
          </label>
        ))}
        {unavailable.map((id) => (
          <label key={id}>
            <input type="checkbox" checked onChange={() => onChange(selected.filter((item) => item !== id))} />
            <span>Unavailable document</span>
          </label>
        ))}
        {documents.length === 0 && <p>This workspace has no documents.</p>}
      </fieldset>
    </details>
  );
}

function formatEmphasis(text: string) {
  return text.split(/(\*\*[^*\n]+\*\*)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**")
      ? <strong key={i}>{part.slice(2, -2)}</strong>
      : part,
  );
}

function AnswerText({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let bullets: string[] = [];
  function flushBullets() {
    if (!bullets.length) return;
    blocks.push(<ul key={blocks.length}>{bullets.map((line, i) => <li key={i}>{formatEmphasis(line)}</li>)}</ul>);
    bullets = [];
  }
  for (const line of text.split(/\r?\n/)) {
    const bullet = line.match(/^\s*[-*•]\s+(.+)$/);
    if (bullet) {
      bullets.push(bullet[1]);
      continue;
    }
    flushBullets();
    const trimmed = line.trim();
    if (trimmed) {
      const heading = trimmed.match(/^#{1,6}\s+(.+)$/);
      blocks.push(heading
        ? <p className="answerHeading" key={blocks.length}>{formatEmphasis(heading[1])}</p>
        : <p key={blocks.length}>{formatEmphasis(trimmed)}</p>);
    }
  }
  flushBullets();
  return <div className="answerText">{blocks}</div>;
}

export function ChatTurn({ message, documents }: { message: ChatMessage; documents: DocumentItem[] }) {
  if (message.role === "user") {
    return <article className="chatMessage user" aria-label="Your question"><p>{message.content}</p></article>;
  }
  return (
    <article className="chatMessage assistant" aria-label="DocuMind answer">
      {message.research_notice && <p role="status">{message.research_notice}</p>}

      <div className="answerByline"><span aria-hidden="true" className="assistantMark">D</span>DocuMind</div>
      {message.research_mode && (
        <small>
          {message.research_mode === "agent" ? (message.cloud_provider === "groq" ? "Groq" : message.cloud_provider === "gemini" ? "Gemini" : "Cloud research") :
            message.cloud_requests ? "Local fallback after cloud research" : "Local"}
        </small>
      )}
      <AnswerText text={message.content} />
      {(!!message.execution_details?.length || !!message.research_steps?.length || message.cloud_requests != null) && (
        <details className="executionDetails">
          <summary>Execution details</summary>
          <dl>
            {message.execution_details?.length && message.cloud_requests != null && (
              <div><dt>Provider calls</dt><dd>{message.cloud_requests}</dd></div>
            )}
            {(message.execution_details?.length ? message.execution_details :
              message.cloud_requests != null ? [{ label: "Recorded cloud calls", status: String(message.cloud_requests), detail: undefined }] : []
            ).map(({ label, status, detail }, index) => (
              <div key={index}><dt>{label}</dt><dd>{status}{detail && " · " + detail}</dd></div>
            ))}
          </dl>
          {!!message.research_steps?.length && (
            <ul>{message.research_steps.map((step, index) => <li key={index}>{step}</li>)}</ul>
          )}
        </details>
      )}
      {message.citations?.length > 0 && (
        <div className="citationList">
          <h3>{message.citations.length === 1 ? "Source" : "Sources"}</h3>
          {message.citations.map((citation) => {
            const filename = citation.document_name || documents.find((doc) => doc.id === citation.document_id)?.original_filename || "Unavailable document";
            return (
              <details className="sourceExcerpt" key={citation.id}>
                <summary>
                  <span className="fileGlyph" aria-hidden="true" />
                  <span className="sourceFilename">{filename}</span>
                  {citation.page_number != null && <span className="sourcePage">Page {citation.page_number}</span>}
                </summary>
                {citation.section_name && <p className="sourceSection">{citation.section_name}</p>}
                <blockquote>{citation.excerpt}</blockquote>
              </details>
            );
          })}
        </div>
      )}
    </article>
  );
}
