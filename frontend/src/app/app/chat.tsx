import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import type { ChatMessage, DocumentItem, ExecutionTrace } from "@/lib/types";

type ScopePickerProps = {
  documents: DocumentItem[];
  selected: string[];
  onChange: (ids: string[]) => void;
  disabled: boolean;
};

export function ScopePicker({ documents, selected, onChange, disabled }: ScopePickerProps) {
  const detailsRef = useRef<HTMLDetailsElement>(null);
  const [query, setQuery] = useState("");
  const ids = new Set(selected);
  const ready = new Set(documents.map(doc => doc.id));
  const unavailable = selected.filter(id => !ready.has(id));
  const count = ids.size - unavailable.length;
  const all = count > 0 && count === documents.length;
  const matches = documents.filter(doc =>
    doc.original_filename.toLowerCase().includes(query.trim().toLowerCase()));
  const label = unavailable.length ? count + " selected · " + unavailable.length + " unavailable"
    : all ? "All workspace documents (" + count + ")"
    : count ? count + " of " + documents.length + " selected" : "No documents selected";

  useEffect(() => {
    // Native label activation can blur the summary before it clicks the input.
    // Only a pointer outside the picker or a real focus transfer should dismiss it.
    function outside(event: PointerEvent) {
      const panel = detailsRef.current;
      if (panel?.open && event.target instanceof Node && !panel.contains(event.target)) panel.open = false;
    }
    document.addEventListener("pointerdown", outside, true);
    return () => document.removeEventListener("pointerdown", outside, true);
  }, []);

  return (
    <details className="scopePicker" ref={detailsRef}
      onBlur={event => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
      }}
      onKeyDown={event => {
        if (event.key === "Escape") {
          event.preventDefault();
          event.currentTarget.open = false;
          event.currentTarget.querySelector("summary")?.focus();
        }
      }}>
      <summary aria-label={"Search in " + label} title={label}>
        <span className="scopeLabel">Search in</span>
        <span className="scopeValue">{label}</span>
      </summary>
      <fieldset disabled={disabled} className="scopeOptions">
        <legend>Documents to search</legend>
        <input type="search" aria-label="Filter documents" placeholder="Find a document…"
          value={query} onChange={event => setQuery(event.target.value)}/>
        <div className="scopeActions">
          <label>
            <input type="checkbox" checked={all} disabled={!documents.length}
              ref={input => { if (input) input.indeterminate = count > 0 && !all; }}
              onChange={event => onChange(event.target.checked ? documents.map(doc => doc.id) : [])}/>
            Select All
          </label>
          <button type="button" onClick={() => onChange([])}>Clear All</button>
        </div>
        <p role="status">{count} of {documents.length} ready documents selected</p>
        <div className="scopeRows">
          {matches.map(doc => (
            <label key={doc.id}>
              <input type="checkbox" value={doc.id} checked={ids.has(doc.id)}
                onChange={event => onChange(event.target.checked
                  ? [...selected, doc.id] : selected.filter(id => id !== doc.id))}/>
              <span>{doc.original_filename}</span>
            </label>
          ))}
          {unavailable.map(id => (
            <label key={id}>
              <input type="checkbox" checked onChange={() => onChange(selected.filter(item => item !== id))}/>
              <span>Unavailable document</span>
            </label>
          ))}
          {!documents.length ? <p>No ready documents in this workspace.</p>
            : !matches.length && <p>No matching documents.</p>}
        </div>
      </fieldset>
    </details>
  );
}

function formatEmphasis(text: string, sources: string[]) {
  return text.split(/(\*\*[^*\n]+\*\*|\[\d+\])/g).map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={i}>{part.slice(2, -2)}</strong>;
    }
    const match = /^\[(\d+)\]$/.exec(part);
    const target = match && sources[Number(match[1]) - 1];
    return target ? <a key={i} href={`#${target}`} onClick={() => {
      const source = document.getElementById(target);
      if (source instanceof HTMLDetailsElement) source.open = true;
    }} aria-label={`Open source ${match[1]}`}>{part}</a> : part;
  });
}

function AnswerText({ text, sources }: { text: string; sources: string[] }) {
  const blocks: ReactNode[] = [];
  let bullets: string[] = [];
  function flushBullets() {
    if (!bullets.length) return;
    blocks.push(<ul key={blocks.length}>{bullets.map((line, i) => <li key={i}>{formatEmphasis(line, sources)}</li>)}</ul>);
    bullets = [];
  }
  const lines = text.split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.trimStart().startsWith("```")) {
      flushBullets();
      const code = [];
      while (++i < lines.length && !lines[i].trimStart().startsWith("```")) code.push(lines[i]);
      blocks.push(<pre key={blocks.length}><code>{code.join("\n")}</code></pre>);
      continue;
    }
    if (line.includes("|") && /^\s*\|?\s*:?-{3,}:?\s*\|/.test(lines[i+1] ?? "")) {
      flushBullets();
      const cells = (row: string) => row.trim().replace(/^\||\|$/g,"").split("|");
      const rows = [];
      i++;
      while (lines[i+1]?.includes("|")) rows.push(cells(lines[++i]));
      blocks.push(<div className="scroll" key={blocks.length}><table>
        <thead><tr>{cells(line).map((v,j) => <th key={j}>{formatEmphasis(v,sources)}</th>)}</tr></thead>
        <tbody>{rows.map((row,k) => <tr key={k}>{row.map((v,j) => <td key={j}>{formatEmphasis(v,sources)}</td>)}</tr>)}</tbody>
      </table></div>);
      continue;
    }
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
        ? <h3 className="answerHeading" key={blocks.length}>{formatEmphasis(heading[1], sources)}</h3>
        : <p key={blocks.length}>{formatEmphasis(trimmed, sources)}</p>);
    }
  }
  flushBullets();
  return <div className="answerText">{blocks}</div>;
}

function ExecutionDetails({ trace, replayed }: { trace: ExecutionTrace; replayed?: boolean }) {
  const rows = [
    ["Status", trace.status + (trace.outcome !== trace.status ? ` · ${trace.outcome.replaceAll("_", " ")}` : "")],
    ["Mode", { basic: "Local Search", semantic: "Semantic search", agent: "Agentic Research" }[trace.mode]],
    ["Provider and model", trace.provider
      ? `${trace.provider} · ${trace.model ?? "model ID unavailable"}`
      : "Local"],
    ["Retrieval", trace.retrieval.join(", ") || "None"],
    ["Evidence", `${trace.retrieved} retrieved, ${trace.discovered} newly discovered`],
    ["Corrective attempts", trace.corrective_attempts],
    ["Verified calculations", trace.calculations],
    ["Memory", `${trace.recent_questions} recent, ${trace.episodic_questions} episodic · Semantic lookup ${trace.semantic_lookup ? "used" : "unused"}`],
    ["Checkpoints", replayed ? "Committed result recovered" : trace.checkpoint.replaceAll("_", " ")],
    ["Citation validation", trace.citations],
    ["Provider calls", trace.provider_calls],
    ["Reported tokens", trace.reported_tokens == null ? "Unavailable" : `${trace.reported_tokens} across ${trace.usage_reports} calls`],
    ["Execution latency", `${trace.latency_ms} ms`],
    ["Correlation ID", trace.correlation_id],
  ];
  return <details className="executionDetails">
    <summary>Execution details</summary>
    <dl>{rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    {!!trace.events.length && <ul>{trace.events.map((event, index) =>
      <li key={index}>{event.label.replaceAll("_", " ")} · {event.status.replaceAll("_", " ")}
        {event.detail && ` · ${event.detail}`}
        {event.effective_on && <p>Effective on {event.effective_on}</p>}
        {!!event.policy_versions?.length && <p>Versions {event.policy_versions.join(", ")}</p>}
        {!!event.graph_paths?.length && <ul>{event.graph_paths.map((path, pathIndex) =>
          <li key={pathIndex}>{path.join(" → ")}</li>)}</ul>}
      </li>,
    )}</ul>}
  </details>;
}

export function ChatTurn({ message, documents }: { message: ChatMessage; documents: DocumentItem[] }) {
  if (message.role === "user") {
    return <article className="chatMessage user" aria-label="Your question"><p>{message.content}</p></article>;
  }
  return (
    <article className="chatMessage assistant" aria-label="DocuMind answer">
      {message.research_notice && <p role="status">{message.research_notice}</p>}

      {message.execution_trace?.outcome.includes("rate_limit") && <p role="status">Provider rate limit reached. Wait before retrying or use Local Search.</p>}
      {message.execution_trace?.status === "partial" && <p role="status">Partial answer · Check the cited evidence and limitations.</p>}
      <div className="answerByline"><span aria-hidden="true" className="assistantMark">D</span>DocuMind</div>
      {message.research_mode && (
        <small>
          {message.research_mode === "agent" ? (message.cloud_provider === "groq" ? "Groq" : message.cloud_provider === "gemini" ? "Gemini" : message.cloud_provider === "openai" ? "OpenAI" : "Cloud research") :
            message.cloud_requests ? "Local fallback after cloud research" : "Local"}
        </small>
      )}
      <AnswerText text={message.content}
        sources={message.citations.map((citation) => `source-${citation.id}`)} />
      {message.execution_trace ? <ExecutionDetails trace={message.execution_trace} replayed={message.replayed} /> : (!!message.execution_details?.length || !!message.research_steps?.length || message.cloud_requests != null) && (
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
              <details id={`source-${citation.id}`} className="sourceExcerpt" key={citation.id}>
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
