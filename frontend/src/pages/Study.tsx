import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { request } from "../services/api";
import { recordingChoices } from "../services/recordings";
import { preferences } from "../services/product";
import type { Doc, Rec } from "./Documents";
interface Item {
  kind: string;
  text: string;
  cites: string[];
  evidence: string;
  owner: string;
  deadline_text: string;
  options: string[];
  answer: string;
  explanation: string;
}
interface Artifact {
  id: number;
  task: string;
  provider: string;
  model: string;
  language: string;
  outdated: boolean;
  edited?: boolean;
  kinds?: string[];
  latency_seconds: number;
  fallback_reason: string | null;
  statistics: { words?: number; source_elements?: number };
  refs: [string, number, number][];
  links: Record<
    string,
    {
      document_id?: number;
      document_revision_id?: number;
      available?: boolean;
      revision_number?: number;
      page_number?: number;
      recording_id?: number;
      start_ms?: number;
    }
  >;
  items: Item[];
}
const tabs: Record<string, string[]> = {
  Summary: [
    "summary",
    "short_summary",
    "detailed_summary",
    "executive_summary",
    "extractive_summary",
    "title",
    "notes",
    "revision_note",
    "quote",
    "disagreement",
  ],
  "Key Concepts": [
    "concept",
    "definition",
    "takeaway",
    "theme",
    "keyword",
    "topic_suggestion",
    "discussion",
  ],
  Chapters: ["chapter"],
  "Action Items": [
    "action",
    "deadline",
    "decision",
    "suggestion",
    "open_question",
    "follow_up",
  ],
  Quiz: ["quiz"],
  Flashcards: ["flashcard"],
};
import { score } from "../services/scoring";
function chapterMap(artifact: Artifact, index: number) {
  const params = new URLSearchParams({
    tab: "maps",
    artifact: String(artifact.id),
    chapter: String(index),
  });
  const links = artifact.items[index].cites.map((c) => artifact.links[c]);
  for (const link of links) {
    if (link.document_id) params.append("document", String(link.document_id));
    else if (link.recording_id)
      params.append("recording", String(link.recording_id));
  }
  return "/search?" + params.toString();
}

export function Study() {
  const [params] = useSearchParams(),
    [docs, setDocs] = useState<Doc[]>([]),
    [recs, setRecs] = useState<Rec[]>([]),
    [rid, setRid] = useState(params.get("recording") || ""),
    [ids, setIds] = useState<number[]>(
      params.get("document") ? [Number(params.get("document"))] : [],
    );
  const [task, setTask] = useState("lecture"),
    [language, setLang] = useState("English"),
    [text, setText] = useState(false),
    [content, setContent] = useState(false);
  const [collections, setCollections] = useState<{
    decks: {
      id: number;
      name: string;
      total: number;
      due: number;
      reviewed: number;
    }[];
    maps: { id: number; topic: string; provider: string }[];
  } | null>(null);
  const [collection, chooseCollection] = useState("All");
  const [history, setHistory] = useState<Artifact[]>([]),
    [art, setArt] = useState<Artifact | null>(null),
    [tab, setTab] = useState("Summary"),
    [error, fail] = useState(""),
    [info, setInfo] = useState("");
  const [jid, setJid] = useState(
      () => Number(sessionStorage.getItem("meetintel.study.job")) || 0,
    ),
    [state, setState] = useState(""),
    [progress, setProgress] = useState(0),
    [answers, setAnswers] = useState<Record<number, string>>({}),
    [reveal, setReveal] = useState<Record<number, boolean>>({});
  useEffect(() => {
    sessionStorage.setItem("meetintel.study.job", String(jid));
  }, [jid]);
  const [editing, setEditing] = useState(-1),
    [value, setValue] = useState("");
  async function load(id: number) {
    const a = await request<Artifact>("/study/artifacts/" + id);
    setArt(a);
    setRid(String(a.refs.find((r) => r[0] === "recording")?.[1] || ""));
    setIds(a.refs.filter((r) => r[0] === "document").map((r) => r[1]));
    setTask(a.task);
    setLang(a.language);
    setText(false);
    setContent(false);
    setAnswers({});
    setReveal({});
    setEditing(-1);
    setTab(
      collection === "Quizzes"
        ? "Quiz"
        : collection === "Flashcards"
          ? "Flashcards"
          : "Summary",
    );
  }
  async function refresh() {
    setDocs(await request<Doc[]>("/documents"));
    setRecs(await recordingChoices<Rec>());
    setHistory(await request<Artifact[]>("/study/artifacts"));
    setCollections(await request("/product/study"));
  }
  useEffect(() => {
    refresh()
      .then(async () => {
        if (params.get("artifact")) await load(Number(params.get("artifact")));
        else setLang((await preferences()).output_language);
      })
      .catch((e) => fail(e.message));
  }, []);
  useEffect(() => {
    if (!jid) return;
    let live = true;
    async function poll() {
      try {
        const j = await request<{
          state: string;
          progress: number;
          artifact_id?: number;
          error: string;
        }>("/study/jobs/" + jid);
        if (!live) return;
        setState(j.state);
        setProgress(j.progress);
        if (j.state === "completed" && j.artifact_id) {
          setJid(0);
          await load(j.artifact_id);
          await refresh();
        } else if (["failed", "interrupted", "cancelled"].includes(j.state)) {
          fail(j.error || j.state);
        }
      } catch (e) {
        if (live) fail((e as Error).message);
      }
    }
    void poll();
    const timer = setInterval(() => void poll(), 1500);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [jid]);
  async function run(fn: () => Promise<void>) {
    fail("");
    try {
      await fn();
    } catch (e) {
      fail((e as Error).message);
    }
  }
  async function generate(regenerate: boolean) {
    const j = await request<{ job_id: number }>("/study/generate", "POST", {
      task,
      language,
      documents: ids,
      recording_id: Number(rid) || null,
      consent_text: text,
      consent_documents: content,
      regenerate,
    });
    setState("queued");
    setProgress(0);
    setJid(j.job_id);
  }
  const selected = recs.find((r) => r.id === Number(rid));
  const local = selected?.metadata.local_only ?? true;
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Study tools</h1>
          <div className="actions">
            <Link to="/study-tools/decks">Flashcard decks and review</Link>
            <Link to="/search?tab=maps">Mind Maps</Link>
            <Link to="/documents">Source materials</Link>
          </div>
          <p>Build cited notes from a transcript, documents, or both.</p>
        </div>
      </div>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <section className="panel media-form">
        <h2>Knowledge sources</h2>
        <div className="live-fields">
          <label>
            Recording
            <select
              value={rid}
              onChange={(e) => {
                setRid(e.target.value);
                setText(false);
              }}
            >
              <option value="">Document only</option>
              {recs.map((r) => (
                <option value={r.id} key={r.id}>
                  {r.title}
                </option>
              ))}
            </select>
          </label>
          <label>
            Generate for
            <select value={task} onChange={(e) => setTask(e.target.value)}>
              <option>lecture</option>
              <option>meeting</option>
              <option>general</option>
            </select>
          </label>
          <label>
            Output language
            <select value={language} onChange={(e) => setLang(e.target.value)}>
              <option>English</option>
              <option>Hindi</option>
            </select>
          </label>
        </div>
        {selected && (
          <label>
            <input
              type="checkbox"
              checked={local}
              onChange={(e) =>
                void run(async () => {
                  await request(
                    "/study/recordings/" +
                      rid +
                      "/privacy?local_only=" +
                      e.target.checked,
                    "PUT",
                  );
                  await refresh();
                })
              }
            />{" "}
            Keep this transcript local for generation
          </label>
        )}
        <fieldset>
          <legend>Source materials</legend>
          {docs
            .filter((d) => d.status === "completed")
            .map((d) => (
              <label key={d.id}>
                <input
                  type="checkbox"
                  checked={ids.includes(d.id)}
                  onChange={(e) =>
                    setIds(
                      e.target.checked
                        ? [...ids, d.id]
                        : ids.filter((i) => i !== d.id),
                    )
                  }
                />
                {d.title} · r{d.number}
                {d.local_only ? " · local only" : ""}
              </label>
            ))}
          <Link to="/documents">Manage documents</Link>
        </fieldset>
        <details>
          <summary>Google generation permissions</summary>
          <p>
            On an eligible free-tier project, Google can receive selected text
            and may use it for product improvement. Local-only sources stay on
            this device.
          </p>
          <label>
            <input
              type="checkbox"
              checked={text}
              onChange={(e) => setText(e.target.checked)}
            />{" "}
            Allow selected transcript text for this request
          </label>
          <label>
            <input
              type="checkbox"
              checked={content}
              onChange={(e) => setContent(e.target.checked)}
            />{" "}
            Allow selected extracted document text for this request
          </label>
          <p>
            Testing Gemini contacts Google and consumes a request from your
            configured budget.
          </p>
          {["ollama", "gemini"].map((p) => (
            <button
              key={p}
              onClick={() =>
                void run(async () => {
                  const r = await request<{
                    available: boolean;
                    model: string;
                  }>("/study/providers/" + p + "/test", "POST");
                  setInfo(
                    r.model + (r.available ? " available" : " unavailable"),
                  );
                })
              }
            >
              Test {p} connection
            </button>
          ))}
          {info && <p role="status">{info}</p>}
        </details>
        <div className="actions">
          <button
            className="primary"
            disabled={
              (!rid && !ids.length) || ["processing", "queued"].includes(state)
            }
            onClick={() => void run(() => generate(false))}
          >
            Generate study material
          </button>
          {art && (
            <button
              disabled={!rid && !ids.length}
              onClick={() => void run(() => generate(true))}
            >
              Regenerate selection
            </button>
          )}
        </div>
        {jid > 0 && (
          <p role="status">
            {state} · {progress}%{" "}
            {["failed", "interrupted", "cancelled"].includes(state) && (
              <button
                onClick={() =>
                  void run(async () => {
                    await request("/jobs/" + jid + "/retry", "POST");
                    setState("queued");
                  })
                }
              >
                Retry
              </button>
            )}
          </p>
        )}
      </section>
      {collections && (
        <div className="product-grid">
          <section className="panel media-form">
            <h2>My decks</h2>
            {!collections.decks.length && <p>No decks saved yet.</p>}
            {collections.decks.map((d) => (
              <div key={d.id}>
                <Link to={"/study-tools/decks?deck=" + d.id}>{d.name}</Link>
                <small>
                  {" "}
                  · {d.due} due · {d.reviewed}/{d.total} reviewed
                </small>
              </div>
            ))}
          </section>
          <section className="panel media-form">
            <h2>Saved mind maps</h2>
            {!collections.maps.length && <p>No maps saved yet.</p>}
            {collections.maps.map((m) => (
              <Link key={m.id} to={"/search?tab=maps&map=" + m.id}>
                {m.topic} · {m.provider}
              </Link>
            ))}
          </section>
        </div>
      )}
      {history.length > 0 && (
        <section className="panel media-form">
          <label>
            Material collection
            <select
              value={collection}
              onChange={(e) => {
                chooseCollection(e.target.value);
                setArt(null);
              }}
            >
              {["All", "Notes", "Quizzes", "Flashcards"].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <label>
            Saved study material
            <select
              value={art?.id || ""}
              onChange={(e) =>
                e.target.value
                  ? void run(() => load(Number(e.target.value)))
                  : setArt(null)
              }
            >
              <option value="">Select an artifact</option>
              {history
                .filter(
                  (a) =>
                    collection === "All" ||
                    (a.kinds || []).some((k) =>
                      collection === "Quizzes"
                        ? k === "quiz"
                        : collection === "Flashcards"
                          ? k === "flashcard"
                          : [
                              "notes",
                              "revision_note",
                              "extractive_summary",
                              "summary",
                              "short_summary",
                            ].includes(k),
                    ),
                )
                .map((a) => (
                  <option value={a.id} key={a.id}>
                    #{a.id} {a.task} · {a.provider}
                    {a.outdated ? " · outdated" : ""}
                  </option>
                ))}
            </select>
          </label>
        </section>
      )}
      {art && (
        <section className="panel media-form">
          <h2>
            {art.task[0].toUpperCase() + art.task.slice(1)} study material
          </h2>
          <p>
            {art.provider} · {art.model} · {art.latency_seconds.toFixed(1)} s{" "}
            {art.edited ? " · edited" : ""}
          </p>
          {art.outdated && (
            <p className="notice">
              Outdated · a selected source changed or was deleted.
            </p>
          )}
          {art.fallback_reason && (
            <p className="notice">{art.fallback_reason}</p>
          )}
          {art.provider === "deterministic" && (
            <p>
              Extractive output in the source language ·{" "}
              {art.statistics.source_elements} passages · {art.statistics.words}{" "}
              words
            </p>
          )}
          <div className="actions">
            {Object.keys(tabs).map((t) => (
              <button
                key={t}
                aria-pressed={tab === t}
                onClick={() => setTab(t)}
              >
                {t}
              </button>
            ))}
          </div>
          {!art.items.some((i) => tabs[tab].includes(i.kind)) && (
            <p>No {tab.toLowerCase()} in this result.</p>
          )}
          {art.items.map(
            (i, k) =>
              tabs[tab].includes(i.kind) && (
                <article className="study-item" key={k}>
                  <small>{i.kind.replaceAll("_", " ")}</small>
                  {i.kind === "chapter" && (
                    <Link to={chapterMap(art, k)}>Map this chapter</Link>
                  )}
                  {editing === k ? (
                    <>
                      <textarea
                        aria-label="Item text"
                        value={value}
                        onChange={(e) => setValue(e.target.value)}
                      />
                      <button
                        onClick={() =>
                          void run(async () => {
                            await request(
                              "/study/artifacts/" + art.id,
                              "PATCH",
                              { index: k, text: value, previous: i.text },
                            );
                            await load(art.id);
                          })
                        }
                      >
                        Save edit
                      </button>
                      <button onClick={() => setEditing(-1)}>Discard</button>
                    </>
                  ) : (
                    <p>{i.text}</p>
                  )}
                  {i.kind === "quiz" && (
                    <>
                      <div className="actions">
                        {i.options.map((o) => (
                          <button
                            key={o}
                            disabled={k in answers}
                            onClick={() => setAnswers({ ...answers, [k]: o })}
                          >
                            {o}
                          </button>
                        ))}
                      </div>
                      {k in answers && (
                        <p>
                          {answers[k] === i.answer
                            ? "Correct"
                            : "Correct answer: " + i.answer}{" "}
                          · {i.explanation}
                        </p>
                      )}
                    </>
                  )}
                  {i.kind === "flashcard" && (
                    <>
                      <button
                        onClick={() =>
                          setReveal({ ...reveal, [k]: !reveal[k] })
                        }
                      >
                        {reveal[k] ? "Hide answer" : "Reveal answer"}
                      </button>
                      {reveal[k] && <p>{i.answer}</p>}
                    </>
                  )}
                  {i.owner && <p>Owner · {i.owner}</p>}
                  {i.deadline_text && (
                    <p>
                      Deadline as spoken · {i.deadline_text} · Review before
                      scheduling
                    </p>
                  )}
                  {i.evidence && <blockquote>{i.evidence}</blockquote>}
                  <div className="actions">
                    {i.cites.map((c) => {
                      const l = art.links[c];
                      if (l?.available === false)
                        return <span key={c}>Source removed</span>;
                      return (
                        l && (
                          <Link
                            key={c}
                            to={
                              l.document_id
                                ? `/documents?d=${l.document_id}&r=${l.document_revision_id}&p=${l.page_number}`
                                : `/recordings/${l.recording_id}?ms=${l.start_ms}&rev=${l.revision_number || ""}`
                            }
                          >
                            {l.document_id
                              ? "Document " +
                                l.document_id +
                                " · p" +
                                l.page_number
                              : "Lecture · " +
                                ((l.start_ms || 0) / 1000).toFixed(1) +
                                " s"}
                          </Link>
                        )
                      );
                    })}
                    {!art.outdated && (
                      <button
                        onClick={() => {
                          setEditing(k);
                          setValue(i.text);
                        }}
                      >
                        Edit item
                      </button>
                    )}
                  </div>
                </article>
              ),
          )}
          {tab === "Flashcards" && (
            <Link to={"/study-tools/decks?artifact=" + art.id}>
              Select cards for a deck
            </Link>
          )}
          {tab === "Quiz" && Object.keys(answers).length > 0 && (
            <p>
              Score · {score(art.items, answers)} /{" "}
              {Object.keys(answers).length} answered
            </p>
          )}
        </section>
      )}
    </>
  );
}
