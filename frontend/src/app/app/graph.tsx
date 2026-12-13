import { useState, type FormEvent } from "react";
import type { DocumentItem } from "@/lib/types";
import { ScopePicker } from "./chat";
import { api } from "@/lib/api";

type Edge = {
  id: string; left: string; right: string; kind: string; excerpt: string; verified: boolean;
  source: {document_id: string; document_name: string; page: number | null; section: string | null; source_id: string};
};

type Props = {
  path: string; documents: DocumentItem[]; selected: string[];
  onChange: (ids: string[]) => void; disabled: boolean;
};

export default function Graph({path, documents, selected, onChange, disabled}: Props) {
  const scoped = documents.filter(doc => selected.includes(doc.id));
  return <section className="library">
    <header className="bar"><div><h2>Knowledge Graph</h2>Explore up to 24 verified relationships.</div>
      <ScopePicker documents={documents} selected={selected} onChange={onChange} disabled={disabled}/>
    </header>
    {disabled ? <p role="status">Loading selection…</p>
      : scoped.length !== selected.length ? <p>Remove unavailable documents before exploring relationships.</p>
      : !scoped.length ? <p>{documents.length ? "Select documents to explore connections." : "Upload documents and wait for processing to explore connections."}</p>
      : <Relationships key={scoped.map(d => d.id).join(",")} path={path} documents={scoped}/>}
  </section>;
}

function Relationships({path, documents}: Pick<Props, "path" | "documents">) {
  const [edges,setEdges] = useState<Edge[]>([]);
  const [node,setNode] = useState("");
  const [kind,setKind] = useState("");
  const [selected,setSelected] = useState("");
  const [status,setStatus] = useState("");
  const [busy,setBusy] = useState(false);
  const [zoom,setZoom] = useState(100);
  const ids = documents.map(d => d.id);
  const available = edges.filter(e => ids.includes(e.source.document_id));
  const shown = available.filter(e => (!kind || kind === e.kind) && (!node || [e.left,e.right,e.source.document_name].includes(node)));
  const current = shown.find(e => e.id === selected) ?? shown[0];

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const query = String(fields.get("query")).trim();
    const doc = String(fields.get("document"));
    if (!query && !doc) {setStatus("Enter a topic or choose a document."); return;}
    setBusy(true);
    setStatus("Looking up relationships…");
    setKind(""); setNode(""); setSelected(""); setEdges([]);
    try {
      const result = await api.post<{paths: Edge[][]; ambiguous_entity: boolean}>(path + "/search/graph", {
        document_ids: ids, as_of: fields.get("date") || null, depth: 3,
        ...(query ? {query} : {entity: doc}),
      });
      const rows = Array.from(new Map(result.paths.flat().map(edge => [edge.id,edge])).values()).slice(0,24);
      setEdges(rows);
      setStatus(result.ambiguous_entity ? "Multiple files share this name. Search by topic." :
        rows.length ? "" : "No verified relationships found. Try a different topic or check back after indexing.");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Graph unavailable.");
    } finally { setBusy(false); }
  }

  return <>
      <form className="sheet bar filters" onSubmit={search}>
        <input name="query" type="search" aria-label="Search relationships" maxLength={1000} placeholder="Search by topic"/>
        <select name="document" aria-label="Document anchor">
          <option value="">Or start from a file</option>
          {documents.map(d => <option key={d.id}>{d.original_filename}</option>)}
        </select>
        <label>As of <input type="date" name="date"/></label>
        <button className="primaryButton" disabled={busy}>Explore</button>
      </form>
      {status && <p role="status">{status}</p>}
      {!!available.length && <div className="sheet">
        <div className="bar filters">
          <select aria-label="Relationship type" value={kind} onChange={e => {setKind(e.target.value); setNode("");}}>
            <option value="">All relationships</option>
            {[...new Set(available.map(e => e.kind))].map(k => <option key={k}>{k}</option>)}
          </select>
          {node && <button className="quiet" onClick={() => setNode("")}>{node} ×</button>}
          <button className="quiet" aria-label="Zoom out" disabled={zoom <= 70} onClick={() => setZoom(zoom-10)}>−</button>
          {zoom}%
          <button className="quiet" aria-label="Zoom in" disabled={zoom >= 160} onClick={() => setZoom(zoom+10)}>+</button>
        </div>
        <div className="network">
          <div className="map"><div style={{fontSize:zoom+"%"}}>
            {shown.map(e => <div className="edge" key={e.id}>
              <button onClick={() => {setNode(e.left);setSelected(e.id);}}>{e.left}</button>
              <button aria-pressed={current?.id === e.id} onClick={() => setSelected(e.id)}>{e.kind.replaceAll("_"," ").toLowerCase()} →</button>
              <button onClick={() => {setNode(e.right);setSelected(e.id);}}>{e.right}</button>
            </div>)}
          </div></div>
          {current && <aside>
            <strong>Relationship evidence</strong>
            <p>{current.left} → {current.right}</p>
            <blockquote>{current.excerpt}</blockquote>
            <button className="quiet" onClick={() => setNode(current.source.document_name)}>{current.source.document_name}</button>
            <p>{current.source.page && "Page " + current.source.page} {current.source.section}</p>
            <small>Source · {current.source.source_id}</small>
          </aside>}
        </div>
      </div>}
  </>;
}
