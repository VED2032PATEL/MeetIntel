import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {SourceWorkspace} from "../components/SourceWorkspace";
import { request } from "../services/api";
import { recordingChoices } from "../services/recordings";
export interface Doc {
  id: number;
  title: string;
  recording_id: number | null;
  local_only: boolean;
  revision: number;
  number: number;
  pages?: number;
  format: string;
  status: string;
  progress: number;
  error?: string;
  job_id: number;
}
export interface Rec {
  id: number;
  title: string;
  metadata: { local_only?: boolean };
}
interface Preview {
  id: number;
  kind: string;
  pages: number;
  number: number;
  warnings: string[];
  elements: { id: number; kind: string; text: string; section: string }[];
}
export function Attached({ id }: { id: number }) {
  const [docs, set] = useState<Doc[]>([]),
    [error, fail] = useState("");
  useEffect(() => {
    request<Doc[]>("/documents")
      .then(set)
      .catch((e) => fail(e.message));
  }, [id]);
  return (
    <section className="panel media-form">
      <h2>Attached materials</h2>
      {error && <p role="alert">{error}</p>}
      {docs
        .filter((d) => d.recording_id === id)
        .map((d) => (
          <p key={d.id}>
            <Link to={"/documents?d=" + d.id}>{d.title}</Link>
          </p>
        ))}
      <Link to={"/documents?attach=" + id}>Manage materials</Link> ·{" "}
      <Link to={"/study-tools?recording=" + id}>
        Generate from this lecture
      </Link>
    </section>
  );
}
export function Documents() {
  const [params, nav] = useSearchParams(),
    did = Number(params.get("d"));
  const [docs, setDocs] = useState<Doc[]>([]),
    [recs, setRecs] = useState<Rec[]>([]),
    [error, fail] = useState(""),
    [busy, setBusy] = useState(false);
  const [files, setFiles] = useState<File[]>([]),
    [title, setTitle] = useState(""),
    [rec, setRec] = useState(params.get("attach") || ""),
    [replace, setReplace] = useState("");
  const [ocr, setOCR] = useState(false),
    [engine, setEngine] = useState("lightweight"),
    [privateDoc, setPrivate] = useState(true);
  const [page, setPage] = useState<Preview | null>(null),
    [match, setMatch] = useState<{
      recording_id: number;
      start_ms: number;
      method: string;
    } | null>(null);
  const [segments, setSegments] = useState<{ id: number; text: string }[]>([]),
    [segment, setSegment] = useState("");
  const [versions, setVersions] = useState<
    { id: number; number: number; pages: number | null }[]
  >([]);
  const refresh = useCallback(async () => {
    setDocs(await request<Doc[]>("/documents"));
  }, []);
  useEffect(() => {
    refresh().catch((e) => fail(e.message));
    recordingChoices<Rec>()
      .then(setRecs)
      .catch((e) => fail(e.message));
  }, [refresh]);
  const active = docs.some((d) => ["processing", "queued"].includes(d.status));
  useEffect(() => {
    if (active) {
      const t = setInterval(
        () => refresh().catch((e) => fail(e.message)),
        1000,
      );
      return () => clearInterval(t);
    }
  }, [active, refresh]);
  const d = docs.find((d) => d.id === did),
    rev = Number(params.get("r")) || d?.revision,
    n = Number(params.get("p")) || 1;
  useEffect(() => {
    let ok = true;
    setPage(null);
    setMatch(null);
    setSegments([]);
    if (did && rev && (d?.status === "completed" || rev !== d?.revision)) {
      request<Preview>(`/documents/${did}/revisions/${rev}/pages/${n}`)
        .then(async (p) => {
          if (!ok) return;
          setPage(p);
          const m = await request<typeof match>("/study/associations/" + p.id);
          if (ok) setMatch(m);
        })
        .catch((e) => {
          if (ok) fail(e.message);
        });
      if (d?.recording_id)
        request<{ segments: typeof segments } | null>(
          `/recordings/${d.recording_id}/transcript`,
        )
          .then((t) => {
            if (ok) setSegments(t?.segments || []);
          })
          .catch((e) => fail(e.message));
    }
    return () => {
      ok = false;
    };
  }, [did, rev, n, d?.status, d?.recording_id]);
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    fail("");
    try {
      await fn();
      await refresh();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    if (did)
      request<typeof versions>("/documents/" + did + "/revisions")
        .then(setVersions)
        .catch((e) => fail(e.message));
  }, [did, d?.revision, d?.status]);
  const choose = (id: number, r: number, p: number) =>
    nav({ d: String(id), r: String(r), p: String(p) });
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Documents</h1>
          <p>Lecture materials and their extracted sources.</p>
        </div>
        <Link to="/study-tools">Study tools</Link>
      </div>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <form
        className="panel media-form"
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            for (const f of files) {
              const ext = f.name.split(".").pop()?.toLowerCase() || "";
              const query = new URLSearchParams({
                extension: ext,
                title: files.length === 1 && title.trim() ? title : f.name,
                local_only: String(privateDoc),
                ocr: String(ocr),
                engine,
              });
              if (rec) query.set("recording_id", rec);
              if (replace) query.set("replace", replace);
              const res = await fetch("/api/documents?" + query, {
                method: "POST",
                headers: { "X-MeetIntel": "workspace" },
                body: f,
              });
              if (!res.ok) {
                const b = await res.json();
                throw new Error(
                  typeof b.detail === "string"
                    ? b.detail
                    : "Unsupported document format.",
                );
              }
              setFiles(pending=>pending.filter(item=>item!==f));
              await refresh();
            }
            setFiles([]);
            setTitle("");
          });
        }}
      >
        <h2>Import materials</h2>
        <p>Upload PDF, PPTX, DOCX, UTF-8 text or Markdown. Convert legacy PPT files to PPTX first.</p>
        <div className="live-fields">
          <label>
            Documents
            <input
              type="file"
              multiple={!replace}
              accept=".pdf,.pptx,.docx,.txt,.md"
              onChange={(e) => setFiles(Array.from(e.target.files || []))}
            />
          </label>
          <label>
            Document title
            <input
              value={title}
              disabled={files.length > 1}
              placeholder="Use filename"
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>
          <label>
            Attach to recording
            <select value={rec} onChange={(e) => setRec(e.target.value)}>
              <option value="">Document only</option>
              {recs.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.title}
                </option>
              ))}
            </select>
          </label>
          <label>
            Revision
            <select
              value={replace}
              onChange={(e) => {
                setReplace(e.target.value);
                setFiles([]);
              }}
            >
              <option value="">New document</option>
              {docs.map((d) => (
                <option key={d.id} value={d.id}>
                  Update {d.title}
                </option>
              ))}
            </select>
          </label>
          <label>
            Extraction
            <select value={engine} onChange={(e) => setEngine(e.target.value)}>
              <option value="lightweight">Lightweight CPU</option>
              <option value="docling">
                Docling PDF (optional installation)
              </option>
            </select>
          </label>
        </div>
        <label>
          <input
            type="checkbox"
            checked={ocr}
            onChange={(e) => setOCR(e.target.checked)}
          />{" "}
          OCR scanned PDFs
        </label>
        <label>
          <input
            type="checkbox"
            checked={privateDoc}
            onChange={(e) => setPrivate(e.target.checked)}
          />{" "}
          Keep new documents local only
        </label>
        <button className="primary" disabled={busy || !files.length}>
          Import documents
        </button>
      </form>
      <section className="panel media-form">
        <h2>{docs.length ? "Document library" : "No documents yet"}</h2>
        {docs.map((doc) => (
          <article className="library-entry" key={doc.id}>
            <div>
              <button onClick={() => choose(doc.id, doc.revision, 1)}>
                {doc.title}
              </button>
              <p>
                {doc.format?.toUpperCase()} · Revision {doc.number} ·{" "}
                {doc.status}
                {doc.status === "processing" ? " " + doc.progress + "%" : ""}
                {doc.pages
                  ? " · " +
                    doc.pages +
                    (doc.format === "pptx" ? " slides" : " pages")
                  : ""}
              </p>
              {doc.error && <p>{doc.error}</p>}
            </div>
            <div>
              <label>
                Attachment
                <select
                  value={doc.recording_id || ""}
                  onChange={(e) =>
                    void run(async () => {
                      await request(
                        "/documents/" +
                          doc.id +
                          (e.target.value
                            ? "?recording_id=" + e.target.value
                            : ""),
                        "PATCH",
                      );
                    })
                  }
                >
                  <option value="">Document only</option>
                  {recs.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.title}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={doc.local_only}
                  onChange={(e) =>
                    void run(async () => {
                      await request(
                        "/documents/" +
                          doc.id +
                          "?local_only=" +
                          e.target.checked,
                        "PATCH",
                      );
                    })
                  }
                />{" "}
                Local only
              </label>
              {["failed", "interrupted", "cancelled"].includes(doc.status) && (
                <button
                  onClick={() =>
                    void run(async () => {
                      await request("/jobs/" + doc.job_id + "/retry", "POST");
                    })
                  }
                >
                  Retry extraction
                </button>
              )}
              <button
                onClick={() => {
                  if (confirm("Delete this document and its revisions?"))
                    void run(async () => {
                      await request("/documents/" + doc.id, "DELETE");
                    });
                }}
              >
                Delete
              </button>
            </div>
          </article>
        ))}
      </section>
      {page && d && (
        <section className="panel media-form">
          <h2>{d.title}</h2>
          <SourceWorkspace key={d.id} kind="document" id={d.id} title={d.title}/>
          <div className="actions">
            <button disabled={n <= 1} onClick={() => choose(did, rev!, n - 1)}>
              Previous
            </button>
            {page.kind} {n} / {page.pages}
            <button
              disabled={n >= page.pages}
              onClick={() => choose(did, rev!, n + 1)}
            >
              Next
            </button>
          </div>
          <label>
            Source revision
            <select
              value={rev}
              onChange={(e) => choose(did, Number(e.target.value), 1)}
            >
              {versions
                .filter((v) => v.pages)
                .map((v) => (
                  <option key={v.id} value={v.id}>
                    Revision {v.number}
                  </option>
                ))}
            </select>
          </label>
          {page.warnings.map((w) => (
            <p className="notice" key={w}>
              {w}
            </p>
          ))}
          {page.elements.map((e) =>
            e.kind === "heading" ? (
              <h3 key={e.id}>{e.text}</h3>
            ) : (
              <p key={e.id} style={{ whiteSpace: "pre-wrap" }}>
                {e.kind === "notes" && <strong>Speaker notes · </strong>}
                {e.text}
              </p>
            ),
          )}
          {match && (
            <Link
              to={"/recordings/" + match.recording_id + "?ms=" + match.start_ms}
            >
              {match.method} · Open recording
            </Link>
          )}
          {segments.length > 0 && (
            <>
              <button
                onClick={() =>
                  void run(async () =>
                    setMatch(
                      await request(
                        "/study/associations/" + page.id + "?semantic=true", "GET", undefined, 190000,
                      ),
                    ),
                  )
                }
              >
                Estimate with local MiniLM
              </button>
              <label>
                Correct associated passage
                <select
                  value={segment}
                  onChange={(e) => setSegment(e.target.value)}
                >
                  <option value="">Select segment</option>
                  {segments.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.text.slice(0, 100)}
                    </option>
                  ))}
                </select>
                <button
                  disabled={!segment}
                  onClick={() =>
                    void run(async () => {
                      await request(
                        "/study/associations/" +
                          page.id +
                          "?segment=" +
                          segment,
                        "PUT",
                      );
                      setMatch(await request("/study/associations/" + page.id));
                    })
                  }
                >
                  Save association
                </button>
              </label>
            </>
          )}
        </section>
      )}
    </>
  );
}
