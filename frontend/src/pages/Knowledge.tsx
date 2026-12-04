import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { request } from "../services/api";
import { recordingChoices } from "../services/recordings";
import {
  MindDiagram,
  Citation,
  type Hit,
  type MapData,
  type Scope,
} from "../components/MindDiagram";
type Choice = { id: number; title: string };
type Chat = { id: number; title: string; scope: Scope };
type Msg = {
  role: string;
  text: string;
  provider?: string;
  model?: string;
  claims?: { text: string; source: string; quote: string }[];
  citations?: Hit[];
  fallback_reason?: string;
};
type Status = {
  available: boolean;
  passages: number;
  encoded: number;
  job: { state: string; progress: number; error?: string } | null;
  folders: { id: number; name: string }[];
};
const all: Scope = {
  recordings: [],
  documents: [],
  attached: false,
  folder_id: null,
};
const slow = <T,>(path: string, body: object) =>
  request<T>("/knowledge" + path, "POST", body, 240000);
export function Knowledge({
  embedded,
  owner,
}: {
  embedded?: "chat" | "maps";
  owner?: { kind: "recording" | "document"; id: number };
} = {}) {
  const [params, setParams] = useSearchParams(),
    tab = embedded || params.get("tab") || "search";
  const [records, setRecords] = useState<Choice[]>([]),
    [docs, setDocs] = useState<Choice[]>([]),
    [scope, setScope] = useState<Scope>(() => ({
      ...all,
      recordings: owner
        ? owner.kind === "recording"
          ? [owner.id]
          : []
        : [...new Set(params.getAll("recording").map(Number))],
      documents: owner
        ? owner.kind === "document"
          ? [owner.id]
          : []
        : [...new Set(params.getAll("document").map(Number))],
    }));
  const [mode, setMode] = useState("hybrid"),
    [kind, setKind] = useState(""),
    [q, setQ] = useState(""),
    [top, setTop] = useState(8),
    [minimum, setMinimum] = useState(0.24);
  const [hits, setHits] = useState<Hit[]>([]),
    [notice, setNotice] = useState(""),
    [error, fail] = useState(""),
    [busy, working] = useState(false),
    [status, setStatus] = useState<Status | null>(null);
  const [chats, setChats] = useState<Chat[]>([]),
    [cid, selectChat] = useState(0),
    [messages, setMessages] = useState<Msg[]>([]);
  const [maps, setMaps] = useState<
      { id: number; topic: string; scope: Scope }[]
    >([]),
    [map, setMap] = useState<MapData | null>(null);
  const [text, setText] = useState(false),
    [content, setContent] = useState(false);
  const perms = { consent_text: text, consent_documents: content };
  const refresh = () => request<Status>("/knowledge/status").then(setStatus);
  async function lists() {
    function allowed(v: { scope: Scope }) {
      return (
        !owner ||
        (!v.scope.folder_id &&
          !v.scope.attached &&
          v.scope.recordings.length + v.scope.documents.length === 1 &&
          (owner.kind === "document"
            ? v.scope.documents
            : v.scope.recordings
          ).includes(owner.id))
      );
    }
    setChats((await request<Chat[]>("/knowledge/chats")).filter(allowed));
    setMaps((await request<typeof maps>("/knowledge/maps")).filter(allowed));
    await refresh();
  }
  useEffect(() => {
    Promise.all([
      recordingChoices<Choice>().then(setRecords),
      request<Choice[]>("/documents").then(setDocs),
      lists(),
    ])
      .then(async () => {
        if (!embedded && params.get("map")) {
          const saved = await request<MapData>(
            "/knowledge/maps/" + Number(params.get("map")),
          );
          changeScope(saved.scope);
          setMap(saved);
        }
      })
      .catch((e) => fail(e.message));
  }, []);
  useEffect(() => {
    if (status?.job && ["processing", "queued"].includes(status.job.state)) {
      const t = setInterval(() => refresh().catch((e) => fail(e.message)), 900);
      return () => clearInterval(t);
    }
  }, [status]);
  function changeScope(s: Scope) {
    setScope(s);
    setMap(null);
    selectChat(0);
    setMessages([]);
    setText(false);
    setContent(false);
    setHits([]);
  }
  async function run(f: () => Promise<void>) {
    working(true);
    fail("");
    try {
      await f();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      working(false);
    }
  }
  async function chat(id: number) {
    const c = await request<Chat & { messages: Msg[] }>(
      "/knowledge/chats/" + id,
    );
    changeScope(c.scope);
    selectChat(c.id);
    setMessages(c.messages);
  }
  async function submit() {
    if (tab === "search") {
      const r = await slow<{ results: Hit[]; notice: string; mode: string }>(
        "/search",
        {
          query: q,
          scope,
          mode,
          top_k: top,
          min_score: minimum,
          kinds: kind ? [kind] : [],
        },
      );
      setHits(r.results);
      setNotice(
        r.notice || r.mode + " retrieval · " + r.results.length + " matches",
      );
    } else {
      let id = cid;
      if (!id) {
        id = (
          await slow<{ id: number }>("/chats", { scope, title: q.slice(0, 90) })
        ).id;
        selectChat(id);
      }
      await slow("/chats/" + id + "/ask", { question: q, mode, ...perms });
      await chat(id);
      setQ("");
    }
    await lists();
  }
  async function build(regen = false) {
    const original = regen ? map : null,
      aid = params.get("artifact"),
      idx = params.get("chapter");
    const s = original?.scope || scope;
    const result = await slow<MapData>("/maps", {
      scope: s,
      ...perms,
      chapter_artifact:
        original?.chapter_artifact ?? (aid ? Number(aid) : null),
      chapter_index: original?.chapter_index ?? (idx ? Number(idx) : null),
    });
    setMap(result);
    await lists();
  }
  return (
    <>
      {!embedded && (
        <>
          <div className="page-head">
            <div>
              <h1>Search and knowledge</h1>
              <p>Find evidence in your recordings and lecture materials.</p>
            </div>
            <Link to="/study-tools">Study tools</Link>
          </div>
          <nav className="actions" aria-label="Knowledge views">
            {[
              ["search", "Search"],
              ["chat", "Assistant"],
              ["maps", "Mind Maps"],
            ].map(([id, name]) => (
              <button
                key={id}
                aria-pressed={tab === id}
                onClick={() => {
                  setParams({ tab: id });
                  fail("");
                  setNotice("");
                }}
              >
                {name}
              </button>
            ))}
          </nav>
        </>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <section className="panel media-form">
        {!embedded && (
          <>
            <h2>Source scope</h2>
            <div className="live-fields">
              <label>
                Recordings
                <select
                  aria-label="Recordings"
                  multiple
                  value={scope.recordings.map(String)}
                  onChange={(e) =>
                    changeScope({
                      ...scope,
                      recordings: Array.from(e.target.selectedOptions, (o) =>
                        Number(o.value),
                      ),
                    })
                  }
                >
                  {records.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.title}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Documents
                <select
                  aria-label="Documents"
                  multiple
                  value={scope.documents.map(String)}
                  onChange={(e) =>
                    changeScope({
                      ...scope,
                      documents: Array.from(e.target.selectedOptions, (o) =>
                        Number(o.value),
                      ),
                    })
                  }
                >
                  {docs.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.title}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Folder
                <select
                  value={scope.folder_id || ""}
                  onChange={(e) =>
                    changeScope({
                      ...scope,
                      folder_id: Number(e.target.value) || null,
                    })
                  }
                >
                  <option value="">All folders</option>
                  {status?.folders.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.name}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label>
              <input
                type="checkbox"
                checked={scope.attached}
                onChange={(e) =>
                  changeScope({ ...scope, attached: e.target.checked })
                }
              />{" "}
              Include documents attached to selected recordings
            </label>
            <button onClick={() => changeScope(all)}>
              Use complete library
            </button>
          </>
        )}
        {tab !== "maps" && (
          <label>
            Retrieval mode
            <select value={mode} onChange={(e) => setMode(e.target.value)}>
              {["hybrid", "keyword", "semantic"].map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
          </label>
        )}
        {tab === "search" ? (
          <>
            <div className="live-fields">
              <label>
                Source type
                <select value={kind} onChange={(e) => setKind(e.target.value)}>
                  <option value="">All types</option>
                  {[
                    "title",
                    "tag",
                    "document",
                    "transcript",
                    "notes",
                    "concept",
                    "definition",
                    "short_summary",
                    "detailed_summary",
                    "executive_summary",
                    "revision_note",
                    "takeaway",
                    "summary",
                    "extractive_summary",
                    "chapter",
                  ].map((k) => (
                    <option key={k} value={k}>
                      {k.replaceAll("_", " ")}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Maximum results
                <input
                  type="number"
                  min="1"
                  max="50"
                  value={top}
                  onChange={(e) => setTop(Number(e.target.value))}
                />
              </label>
              <label>
                Minimum relevance
                <input
                  type="number"
                  step=".01"
                  min="0"
                  max="1"
                  value={minimum}
                  onChange={(e) => setMinimum(Number(e.target.value))}
                />
              </label>
            </div>
            <details>
              <summary>Local index</summary>
              <p>
                {status?.passages ?? 0} passages · {status?.encoded ?? 0}{" "}
                embedded ·{" "}
                {status?.available
                  ? "MiniLM on CPU"
                  : "Embedding model unavailable"}
              </p>
              <button
                onClick={() =>
                  run(async () => {
                    await slow("/reindex", {});
                    await refresh();
                  })
                }
              >
                Reindex library
              </button>{" "}
              {status?.job?.state} {status?.job?.progress}% {status?.job?.error}
            </details>
          </>
        ) : (
          <details>
            <summary>Cloud permissions for this request</summary>
            <p>
              Google may receive the question and excerpts from eligible
              sources. Local-only sources keep the selected scope on this
              device.
            </p>
            <label>
              <input
                type="checkbox"
                checked={text}
                onChange={(e) => setText(e.target.checked)}
              />{" "}
              Allow transcript text
            </label>
            <label>
              <input
                type="checkbox"
                checked={content}
                onChange={(e) => setContent(e.target.checked)}
              />{" "}
              Allow extracted document text
            </label>
          </details>
        )}
      </section>
      {tab === "chat" && (
        <section className="panel media-form">
          <label>
            Conversation
            <select
              value={cid || ""}
              onChange={(e) =>
                e.target.value
                  ? run(() => chat(Number(e.target.value)))
                  : changeScope(scope)
              }
            >
              <option value="">New conversation</option>
              {chats.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title}
                </option>
              ))}
            </select>
          </label>
          {cid > 0 && (
            <button
              onClick={() =>
                confirm("Delete this conversation?") &&
                run(async () => {
                  await request("/knowledge/chats/" + cid, "DELETE");
                  changeScope(scope);
                  await lists();
                })
              }
            >
              Delete conversation
            </button>
          )}
          {messages.map((m, i) => (
            <article key={i}>
              <h3>
                {m.role === "user"
                  ? "Question"
                  : m.provider === "extractive"
                    ? "Retrieved evidence"
                    : "Answer"}
              </h3>
              <p style={{ whiteSpace: "pre-line" }}>{m.text}</p>
              {m.provider && (
                <small>
                  {m.provider} · {m.model} {m.fallback_reason}
                </small>
              )}
              {m.claims?.map((c, j) => {
                const h = m.citations?.find((h) => h.id === c.source);
                return (
                  h && (
                    <details key={j}>
                      <summary>Evidence {j + 1}</summary>
                      <blockquote>{c.quote}</blockquote>
                      <Citation h={h} />
                    </details>
                  )
                );
              })}
            </article>
          ))}
        </section>
      )}
      {tab !== "maps" ? (
        <>
          <form
            className="panel media-form"
            onSubmit={(e) => {
              e.preventDefault();
              void run(submit);
            }}
          >
            <label>
              {tab === "chat" ? "Question" : "Search materials"}
              <input
                required
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
            </label>
            <button className="primary" disabled={busy || !q.trim()}>
              {busy
                ? "Working…"
                : tab === "chat"
                  ? "Ask assistant"
                  : "Search library"}
            </button>
            {tab === "chat" && (
              <div className="actions">
                {(hits.length
                  ? hits
                      .slice(0, 3)
                      .map(
                        (h) =>
                          "What do the materials say about " +
                          h.excerpt.split(/\s+/).slice(0, 5).join(" ") +
                          "?",
                      )
                  : [
                      "What decisions were agreed?",
                      "What definitions appear in these materials?",
                    ]
                ).map((v, i) => (
                  <button key={i} type="button" onClick={() => setQ(v)}>
                    {v}
                  </button>
                ))}
              </div>
            )}
          </form>
          {tab === "search" && (
            <section className="panel media-form">
              <p role="status">{notice}</p>
              {hits.map((h) => (
                <article key={h.id} className="study-item">
                  <small>
                    {h.kind} · {h.score.toFixed(2)}
                  </small>
                  <h3>
                    <Citation h={h} />
                  </h3>
                  <p>{h.excerpt}</p>
                </article>
              ))}
            </section>
          )}
        </>
      ) : (
        <>
          <section className="panel media-form">
            <h2>Mind maps</h2>
            {params.has("chapter") && (
              <p>Using the selected chapter’s cited passages.</p>
            )}
            <div className="actions">
              <button
                className="primary"
                disabled={busy}
                onClick={() => run(() => build())}
              >
                Generate mind map
              </button>
              {map && (
                <>
                  <button
                    disabled={busy}
                    onClick={() => run(() => build(true))}
                  >
                    Regenerate map
                  </button>
                  <button
                    disabled={busy}
                    onClick={() =>
                      confirm("Delete this saved map?") &&
                      run(async () => {
                        await request("/knowledge/maps/" + map.id, "DELETE");
                        setMap(null);
                        await lists();
                      })
                    }
                  >
                    Delete map
                  </button>
                </>
              )}
            </div>
            <label>
              Saved maps
              <select
                value={map?.id || ""}
                onChange={(e) =>
                  e.target.value
                    ? run(async () => {
                        const saved = await request<MapData>(
                          "/knowledge/maps/" + e.target.value,
                        );
                        changeScope(saved.scope);
                        setMap(saved);
                      })
                    : setMap(null)
                }
              >
                <option value="">Choose a map</option>
                {maps.map((m) => (
                  <option value={m.id} key={m.id}>
                    {m.topic} · #{m.id}
                  </option>
                ))}
              </select>
            </label>
          </section>
          {map && <MindDiagram key={map.id} map={map} onChange={setMap} />}
        </>
      )}
    </>
  );
}
