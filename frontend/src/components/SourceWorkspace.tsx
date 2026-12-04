import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { request } from "../services/api";
import { sourceName, sourceUrl, type Ref } from "../services/product";
import { Knowledge } from "../pages/Knowledge";
import { Tasks } from "../pages/Tasks";

const categories: Record<string, string[]> = {
  Summary: [
    "title",
    "summary",
    "short_summary",
    "detailed_summary",
    "executive_summary",
    "extractive_summary",
  ],
  Notes: ["notes", "revision_note", "takeaway"],
  Concepts: ["concept", "definition", "keyword", "theme", "topic_suggestion"],
  Chapters: ["chapter"],
  Quiz: ["quiz"],
  Flashcards: ["flashcard"],
};
type Material = {
  id: number;
  task: string;
  provider: string;
  outdated: boolean;
  refs: [string, number, number][];
  kinds: string[];
};
type Item = {
  kind: string;
  text: string;
  answer: string;
  options: string[];
  explanation: string;
  cites: string[];
};
export function SourceWorkspace({
  kind,
  id,
  title,
  hasTranscript,
}: {
  kind: "recording" | "document";
  id: number;
  title: string;
  hasTranscript?: boolean;
}) {
  const [tab, setTab] = useState("Summary"),
    [materials, setList] = useState<Material[]>([]),
    [aid, choose] = useState(0);
  const [artifact, setArtifact] = useState<{
    items: Item[];
    links: Record<string, Ref>;
    provider: string;
    model: string;
  } | null>(null);
  const [err, fail] = useState(""),
    [loading, wait] = useState(true),
    [answers, answer] = useState<Record<number, string>>({});
  useEffect(() => {
    let active = true;
    wait(true);
    request<Material[]>("/study/artifacts")
      .then((rows) => {
        if (active)
          setList(
            rows.filter((v) => v.refs.some(([k, i]) => k === kind && i === id)),
          );
      })
      .catch((e) => active && fail(e.message))
      .finally(() => active && wait(false));
    return () => {
      active = false;
    };
  }, [id, kind]);
  const choices = materials.filter((m) =>
    categories[tab]?.some((k) => m.kinds.includes(k)),
  );
  const selected = choices.find((m) => m.id === aid) || choices[0];
  useEffect(() => {
    let active = true;
    setArtifact(null);
    answer({});
    if (selected)
      request<NonNullable<typeof artifact>>("/study/artifacts/" + selected.id)
        .then((a) => active && setArtifact(a))
        .catch((e) => active && fail(e.message));
    return () => {
      active = false;
    };
  }, [selected?.id, tab]);
  return (
    <section className="panel media-form">
      <h2>Source workspace</h2>
      <div className="actions" aria-label="Source tools">
        {[
          ...Object.keys(categories),
          "Mind maps",
          "Assistant",
          "Tasks",
          "Exports",
        ].map((v) => (
          <button key={v} aria-pressed={v === tab} onClick={() => setTab(v)}>
            {v}
          </button>
        ))}
      </div>
      {err && <p role="alert">{err}</p>}
      {categories[tab] && (
        <>
          {loading ? (
            <p>Loading materials…</p>
          ) : !choices.length ? (
            <p>No {tab.toLowerCase()} saved for this source.</p>
          ) : (
            <label>
              Source study material
              <select
                value={selected?.id}
                onChange={(e) => choose(Number(e.target.value))}
              >
                {choices.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.task} #{m.id} · {m.provider}
                    {m.outdated ? " · outdated" : ""}
                  </option>
                ))}
              </select>
            </label>
          )}
          {artifact && (
            <>
              <small>
                {artifact.provider} · {artifact.model}
              </small>
              {artifact.items.map(
                (v, i) =>
                  categories[tab]?.includes(v.kind) && (
                    <article key={i} className="study-item">
                      <p>{v.text}</p>
                      {v.kind === "quiz" && (
                        <div className="actions">
                          {v.options.map((o) => (
                            <button
                              key={o}
                              disabled={i in answers}
                              onClick={() => answer({ ...answers, [i]: o })}
                            >
                              {o}
                            </button>
                          ))}
                        </div>
                      )}
                      {v.kind === "flashcard" && (
                        <button
                          onClick={() => answer({ ...answers, [i]: v.answer })}
                        >
                          Reveal answer
                        </button>
                      )}
                      {i in answers && (
                        <p>
                          {v.kind === "quiz"
                            ? answers[i] === v.answer
                              ? "Correct"
                              : "Correct answer: " + v.answer
                            : v.answer}{" "}
                          · {v.explanation}
                        </p>
                      )}
                      {v.cites.map((c) => {
                        const r = artifact.links[c];
                        return r?.available === false ? (
                          <p key={c}>{r.title} · source removed</p>
                        ) : (
                          r && (
                            <p key={c}>
                              <Link to={sourceUrl(r)}>
                                {sourceName({
                                  ...r,
                                  title:
                                    r.title ||
                                    (r.document_id
                                      ? "Document " + r.document_id
                                      : "Recording " + r.recording_id),
                                })}
                              </Link>
                            </p>
                          )
                        );
                      })}
                    </article>
                  ),
              )}
            </>
          )}
          <div className="actions">
            <Link to={"/study-tools?" + kind + "=" + id}>
              Generate study material
            </Link>
            {tab === "Flashcards" && selected && (
              <Link to={"/study-tools/decks?artifact=" + selected.id}>
                Add to a deck
              </Link>
            )}
          </div>
        </>
      )}
      {(tab === "Mind maps" || tab === "Assistant") && (
        <Knowledge
          key={tab + "-" + kind + id}
          embedded={tab === "Assistant" ? "chat" : "maps"}
          owner={{ kind, id }}
        />
      )}
      {tab === "Tasks" && <Tasks source={kind + "-" + id} />}
      {tab === "Exports" && (
        <>
          <p>{title}</p>
          <Link to={"/tasks?source=" + kind + "-" + id}>
            Export reviewed tasks and calendar files
          </Link>
          <Link to="/study-tools/decks">Export flashcard decks</Link>
          {hasTranscript && (
            <div className="actions">
              {["srt", "vtt", "txt"].map((fmt) => (
                <a
                  key={fmt}
                  download
                  href={"/api/recordings/" + id + "/subtitles/" + fmt}
                >
                  Download {fmt.toUpperCase()}
                </a>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}
