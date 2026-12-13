import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, upload } from "@/lib/api";
import type { DocumentItem as Doc } from "@/lib/types";
import { DocumentPolicy } from "./document-policy";
import { LocalSearch } from "./local-search";

const icons = {
  library: "M3 5h7l2 3h9v12H3z M3 10h18",
  chat: "M4 4h16v13H9l-5 4z M8 9h8 M8 13h5",
  graph: "M10 6a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0-5 0 M3 18a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0-5 0 M16 18a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0-5 0 M11 8l-5 8m8-8 4 8M8 18h8",
  upload: "M12 16V3m-5 5 5-5 5 5M4 14v6h16v-6",
  search: "M17 10a7 7 0 1 1-14 0a7 7 0 1 1 14 0m-2 5 6 6",
  logout: "M10 4H4v16h6m-1-8h12m-5-5 5 5-5 5",
  close: "M6 6l12 12M6 18 18 6",
  file: "M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h4",
};
export function Icon({ name }: { name: keyof typeof icons }) {
  return <svg aria-hidden="true" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={icons[name]}/></svg>;
}

function Drawer({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = ref.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return <dialog ref={ref} aria-label={title} onCancel={close}>
    <header className="bar"><h2>{title}</h2><button className="quiet" onClick={close} aria-label="Close"><Icon name="close"/></button></header>
    {children}
  </dialog>;
}

type Section = { id: string; page_number: number | null; section_name: string | null; content: string };
function Preview({ path }: { path: string }) {
  const [sections, setSections] = useState<Section[]>([]);
  const [status, setStatus] = useState("Loading preview…");
  useEffect(() => {
    let active = true;
    api.get<Section[]>(path + "/extracted").then(rows => {
      if (!active) return;
      setSections(rows);
      setStatus(rows.length ? "" : "No extracted text available.");
    }).catch(() => { if (active) setStatus("Preview unavailable. Download the original to read it."); });
    return () => { active = false; };
  }, [path]);
  return <details open aria-label="Document preview" className="preview"><summary>Text preview</summary>
    {status && <p role="status">{status}</p>}
    {sections.map(s => <article key={s.id}><h4>{s.page_number && "Page " + s.page_number} {s.section_name}</h4><p>{s.content}</p></article>)}
  </details>;
}

function RelationshipStatus({path, documents, file}: {path: string; documents: Doc[]; file: Doc}) {
  const [notice,setNotice] = useState("");
  const [busy,setBusy] = useState(false);
  async function check() {
    setBusy(true);
    setNotice("Checking verified relationships…");
    try {
      const result = await api.post<{paths: unknown[][]; ambiguous_entity: boolean}>(path + "/search/graph", {
        entity:file.original_filename, document_ids: documents.map(d => d.id), depth:1,
      });
      setNotice(result.ambiguous_entity ? "Multiple files share this name." : result.paths.length
        ? result.paths.length + " verified connections found. Explore them in Knowledge Graph."
        : "No direct connections found. Graph indexing may still be in progress.");
    } catch {
      setNotice("Could not check relationships. Try again.");
    } finally { setBusy(false); }
  }
  return <div className="bar">
    <button className="quiet" disabled={busy} onClick={check}>Check graph connections</button>
    <span role="status">{notice}</span>
  </div>;
}

function validity(doc: Doc, date: string) {
  const m = doc.policy_metadata;
  if (!m) return "Unknown";
  if ((m.status === "withdrawn" && !m.valid_to) || m.status === "draft") return m.status;
  if (m.valid_from && m.valid_from > date) return "Future-effective";
  if (m.valid_to && m.valid_to <= date) return m.status === "superseded" ? "Superseded" : "Expired";
  if (m.status === "superseded" && !m.valid_to) return "Superseded";
  return m.valid_from && (m.valid_to || m.open_ended) ? "Active" : "Unknown";
}

type Transfer = { file: File; percent: number; error?: string; id?: string };
type Props = {
  path: string; documents: Doc[]; busy: boolean; setBusy: (value: boolean) => void;
  save: (item: Doc) => void; download: (item: Doc) => void; remove: (item: Doc) => void;
  reindex?: (item: Doc) => void; indexing: string | null;
  selected: string[]; select: (ids: string[]) => void; ask: () => void;
};

export function Library({path, documents, busy, setBusy, save, download, remove, reindex, indexing, selected, select, ask}: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [jobs, setJobs] = useState<Transfer[]>([]);
  const [drag, setDrag] = useState(false);
  const [query, setQuery] = useState("");
  const [date, setDate] = useState("");
  const [drawer, setDrawer] = useState("");
  const current = documents.find(d => d.id === drawer);
  const today = new Date().toLocaleDateString("sv-SE");
  const rows = documents.filter(d => d.original_filename.toLowerCase().includes(query.trim().toLowerCase())
    && (!date || validity(d, date) === "Active"));
  const ready = documents.filter(d => d.status === "completed");
  const selectable = rows.filter(d => d.status === "completed").map(d => d.id);
  const all = selectable.length > 0 && selectable.every(id => selected.includes(id));
  const pick = () => input.current?.click();

  async function send(files: File[], retry?: number) {
    if (busy || !files.length) return;
    setBusy(true);
    const start = retry ?? jobs.length;
    const pending = files.map(file => ({ file, percent: 0 }));
    setJobs(old => retry === undefined ? [...old, ...pending] : old.map((job,i) => i === retry ? pending[0] : job));
    try {
      for (const [index, file] of files.entries()) {
        const update = (patch: Partial<Transfer>) => setJobs(old => old.map((job,i) => i === start + index ? {...job, ...patch} : job));
        try {
          const item = await upload<Doc>(path + "/documents", file, percent => update({percent}));
          save(item);
          update({id:item.id, percent:100});
        } catch (error) {
          update({error: error instanceof Error ? error.message : "Unable to upload file."});
        }
      }
    } finally { setBusy(false); }
  }

  return <section className="library">
    <header className="bar">
      <div><h2>Documents</h2><span>{documents.length} files · {ready.length} ready for research</span></div>
      <button className="primaryButton" disabled={busy} onClick={pick}><Icon name="upload"/>Upload Files</button>
    </header>
    <input hidden type="file" multiple ref={input} accept=".pdf,.docx,.txt,.xlsx,.csv,.pptx" onChange={e => {
      void send(Array.from(e.target.files ?? [])); e.target.value = "";
    }}/>
    <button className={"drop" + (drag ? " over" : "")} onClick={pick} disabled={busy}
      onDragOver={e => {e.preventDefault(); setDrag(true);}} onDragLeave={() => setDrag(false)}
      onDrop={e => {e.preventDefault(); setDrag(false); void send(Array.from(e.dataTransfer.files));}}>
      <Icon name="upload"/><span><strong>{busy && jobs.length ? "Updating library…" : documents.length ? "Drop files here or browse" : "No documents yet · Upload your first files"}</strong>
      <small>PDF, DOCX, XLSX, PPTX, CSV or TXT · Select multiple files</small></span>
    </button>
    {jobs.length > 0 && <details className="transfers" open={busy || jobs.some(j => j.error)}>
      <summary>{jobs.filter(j => j.id).length} of {jobs.length} uploaded</summary>
      <div>{jobs.map(({file, percent, error, id},i) => <div className="bar" key={i}>
        <span>{file.name}</span>
        {error ? <><span role="alert">{error}</span><button className="quiet" disabled={busy} onClick={() => send([file], i)}>Retry</button></> :
          <><progress aria-label={file.name} value={percent} max="100"/>{id ? documents.find(d => d.id === id)?.status ?? "Uploaded" : percent + "%"}</>}
      </div>)}</div>
      <button className="quiet" disabled={busy} onClick={() => setJobs([])}>Dismiss uploads</button>
    </details>}
    {documents.length > 0 && <div className="sheet">
      <div className="bar filters">
        <label className="find"><Icon name="search"/><input type="search" aria-label="Search documents" placeholder="Search filenames" value={query} onChange={e => setQuery(e.target.value)}/></label>
        <label>As of <input type="date" value={date} onChange={e => setDate(e.target.value)}/></label>
        {(query || date) && <button className="quiet" onClick={() => {setQuery("");setDate("");}}>Clear filters ({rows.length} of {documents.length})</button>}
        <button className="quiet" onClick={() => setDrawer("search")}>Search contents</button>
        {!!selected.length && <button className="primaryButton" disabled={busy} onClick={ask}>Ask AI ({selected.length})</button>}
      </div>
      <div className="scroll"><table><thead><tr>
        <th><input type="checkbox" aria-label="Select all visible ready files" checked={all} disabled={!selectable.length}
          onChange={() => select(all ? selected.filter(id => !selectable.includes(id)) : [...new Set([...selected,...selectable])])}/></th>
        <th>File name</th><th>Uploaded</th><th>Version</th><th>Effective dates</th><th>Status</th>
      </tr></thead><tbody>{rows.map(d => {
        const m = d.policy_metadata;
        const state = validity(d,date || today);
        return <tr className="documentRow" key={d.id}>
          <td><input type="checkbox" aria-label={"Select " + d.original_filename} checked={selected.includes(d.id)}
            disabled={d.status !== "completed"} onChange={e => select(e.target.checked ? [...selected,d.id] : selected.filter(id => id !== d.id))}/></td>
          <td><button className="filename" onClick={() => setDrawer(d.id)}><Icon name="file"/><span>{d.original_filename}
            <small>{d.original_filename.split(".").pop()?.toUpperCase()} · {(d.byte_size/1024).toFixed(1)} KB</small><small className="mobileMeta">{m?.version && "v" + m.version + " · "}{state}</small></span></button></td>
          <td>{new Date(d.created_at).toLocaleDateString("en-GB",{month:"short",day:"numeric",year:"numeric"})}</td>
          <td>{m?.version ?? "—"}</td><td>{m?.valid_from || m?.valid_to ? (m.valid_from ?? "?") + " – " + (m.valid_to ?? (m.open_ended ? "Open" : "?")) : "—"}<small>{state}</small></td>
          <td><span className={"pill " + (d.policy_sync_pending || indexing === d.id ? "indexing" : d.status)}>{indexing === d.id || d.policy_sync_pending ? "Indexing" : d.status}</span>
            {d.processing_note && <small>{d.processing_note}</small>}
            {d.status === "failed" && <button className="quiet" disabled={busy} onClick={() => {
              const job = jobs.find(j => j.id === d.id);
              if (job) void send([job.file]); else pick();
            }}>Retry upload</button>}</td>
        </tr>;
      })}</tbody></table></div>
      {!rows.length && <p className="hint">No files match these filters. Clear filters to see all {documents.length} files.</p>}
    </div>}
    {drawer === "search" && <Drawer title="Search contents" close={() => setDrawer("")}><LocalSearch path={path} documents={documents}/></Drawer>}
    {current && <Drawer title={current.original_filename} close={() => setDrawer("")}>
      <div className="bar">
        <button className="quiet" onClick={() => download(current)}>Download</button>
        {reindex && current.status === "completed" && <button className="quiet" disabled={!!indexing} onClick={() => reindex(current)}>Re-index</button>}
        <button className="quiet danger" aria-label={"Delete " + current.original_filename} disabled={busy} onClick={() => remove(current)}>Delete</button>
      </div>
      <p>Ingestion · {current.status} {current.processing_note}
        {current.status === "completed" && (current.policy_sync_pending ? " · Index update pending" : " · Searchable")}</p>
      {current.status === "completed" && <RelationshipStatus path={path} documents={ready} file={current}/>}
      {current.status === "completed" && <Preview path={path + "/documents/" + current.id}/>}
      <DocumentPolicy path={path} selected={current.id} documents={documents} onSaved={save}/>
    </Drawer>}
  </section>;
}
