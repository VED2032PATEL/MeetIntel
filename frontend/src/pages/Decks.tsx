import { useState, useEffect } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { request } from "../services/api";
import {
  download,
  sourceName,
  sourceUrl,
  tags,
  type Deck,
  type Card,
  type Ref,
} from "../services/product";

type Generated = {
  id: number;
  task: string;
  provider: string;
  outdated: boolean;
  refs: [string, number, number][];
};
type Hit = Ref & { id: string; excerpt: string; revision_id: number };
export function Decks() {
  const [params] = useSearchParams();
  const [rows, setRows] = useState<Deck[]>([]),
    [did, choose] = useState(0),
    [name, setName] = useState(""),
    [tag, setTag] = useState("");
  const [artifacts, setArts] = useState<Generated[]>([]),
    [aid, setAid] = useState(params.get("artifact") || ""),
    [items, setItems] = useState<
      { kind: string; text: string; answer: string }[]
    >([]),
    [checked, pick] = useState<number[]>([]);
  const [filter, setFilter] = useState(""),
    [topic, setTopic] = useState(""),
    [revealed, show] = useState(0),
    [editing, edit] = useState<Card | null>(null);
  const [error, fail] = useState(""),
    [msg, info] = useState(""),
    [busy, wait] = useState(false),
    [query, setQuery] = useState(""),
    [hits, results] = useState<Hit[]>([]),
    [source, setSource] = useState("");
  const [front, q] = useState(""),
    [back, a] = useState(""),
    [extra, explain] = useState(""),
    [cardTags, tagCard] = useState("");
  const deck = rows.find((d) => d.id === did);
  async function refresh() {
    setRows(await request<Deck[]>("/decks"));
  }
  useEffect(() => {
    Promise.all([
      request<Deck[]>("/decks").then((ds) => {
        setRows(ds);
        const saved = ds.find((d) => d.id === Number(params.get("deck")));
        if (saved) select(saved);
      }),
      request<Generated[]>("/study/artifacts").then(setArts),
    ]).catch((e) => fail(e.message));
  }, []);
  useEffect(() => {
    let live = true;
    setItems([]);
    pick([]);
    if (aid)
      request<{ items: typeof items }>("/study/artifacts/" + aid)
        .then((v) => {
          if (live) setItems(v.items);
        })
        .catch((e) => fail(e.message));
    return () => {
      live = false;
    };
  }, [aid]);
  function select(d?: Deck) {
    setFilter("");
    setTopic("");
    choose(d?.id || 0);
    setName(d?.name || "");
    setTag(d?.tags.join(", ") || "");
    edit(null);
    show(0);
    q("");
    a("");
    explain("");
    tagCard("");
    info("");
  }
  async function run(fn: () => Promise<string>) {
    wait(true);
    fail("");
    info("");
    try {
      const message = await fn();
      await refresh();
      info(message);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  const cards = (deck?.cards || []).filter(
    (c) =>
      (!filter ||
        c.sources?.some(
          (r) =>
            sourceUrl(r).split("?")[0] +
              "?" +
              (r.document_id || r.recording_id) ===
            filter,
        )) &&
      (!topic ||
        [...(deck?.tags || []), ...(c.tags || [])].some((t) =>
          t.toLowerCase().includes(topic.toLowerCase()),
        )),
  );
  const sources = new Map<string, string>();
  for (const c of deck?.cards || [])
    for (const r of c.sources || [])
      sources.set(
        sourceUrl(r).split("?")[0] + "?" + (r.document_id || r.recording_id),
        r.title,
      );
  const due = cards.filter((c) => c.ready),
    current = due[0];
  function fill(c: Card) {
    edit(c);
    q(c.front);
    a(c.back);
    explain(c.explanation || "");
    tagCard((c.tags || []).join(", "));
  }
  return (
    <>
      <header className="page-head">
        <div>
          <h1>Flashcard decks</h1>
          <p>Collect cited cards, review them locally and export to Anki.</p>
        </div>
        <Link to="/study-tools">Study tools</Link>
      </header>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {msg && (
        <p role="status" className="notice">
          {msg}
        </p>
      )}
      <fieldset className="product-fields" disabled={busy}>
        <div className="product-grid">
          <section className="panel media-form">
            <h2>Deck library</h2>
            <label>
              Saved deck
              <select
                value={did || ""}
                onChange={(e) =>
                  select(rows.find((v) => v.id === Number(e.target.value)))
                }
              >
                <option value="">New deck</option>
                {rows.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name} · {d.cards.length} cards
                  </option>
                ))}
              </select>
            </label>
            <label>
              Deck name
              <input
                value={name}
                maxLength={160}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <label>
              Deck tags (comma separated)
              <input value={tag} onChange={(e) => setTag(e.target.value)} />
            </label>
            <button
              className="primary"
              disabled={!name.trim()}
              onClick={() =>
                run(async () => {
                  const d = await request<Deck>(
                    did ? "/decks/" + did : "/decks",
                    did ? "PATCH" : "POST",
                    { name, tags: tags(tag) },
                  );
                  select(d);
                  return "Deck saved.";
                })
              }
            >
              {did ? "Save deck" : "Create deck"}
            </button>
          </section>
          <section className="panel media-form">
            <h2>Scheduled review</h2>
            {deck ? (
              <>
                <label>
                  Filter by source
                  <select
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                  >
                    <option value="">All sources</option>
                    {[...sources].map(([id, title]) => (
                      <option key={id} value={id}>
                        {title}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Filter by topic tag
                  <input
                    value={topic}
                    onChange={(e) => setTopic(e.target.value)}
                  />
                </label>
                <p>
                  {due.length} due ·{" "}
                  {cards.filter((c) => c.review_count > 0).length} of{" "}
                  {cards.length} reviewed
                </p>
                {current ? (
                  <>
                    <h3>{current.front}</h3>
                    {revealed === current.id ? (
                      <>
                        <p>{current.back}</p>
                        <p>{current.explanation}</p>
                        <div className="actions">
                          {["known", "review"].map((v) => (
                            <button
                              key={v}
                              onClick={() =>
                                run(async () => {
                                  await request(
                                    "/decks/" +
                                      did +
                                      "/cards/" +
                                      current.id +
                                      "/reviews",
                                    "POST",
                                    {
                                      outcome: v,
                                      previous_reviews: current.review_count,
                                    },
                                  );
                                  show(0);
                                  return "Review saved.";
                                })
                              }
                            >
                              {v === "known" ? "Known" : "Needs review"}
                            </button>
                          ))}
                        </div>
                      </>
                    ) : (
                      <button onClick={() => show(current.id)}>
                        Reveal card
                      </button>
                    )}
                  </>
                ) : (
                  <p>No cards due in this selection.</p>
                )}
              </>
            ) : (
              <p>Choose or create a deck to start reviewing.</p>
            )}
          </section>
        </div>
        {deck && (
          <>
            <section className="panel media-form">
              <h2>Add generated flashcards</h2>
              <label>
                Study material
                <select value={aid} onChange={(e) => setAid(e.target.value)}>
                  <option value="">Choose material</option>
                  {artifacts
                    .filter((v) => !v.outdated)
                    .map((v) => (
                      <option value={v.id} key={v.id}>
                        {v.task} #{v.id} · {v.provider}
                      </option>
                    ))}
                </select>
              </label>
              {items.map(
                (v, i) =>
                  v.kind === "flashcard" && (
                    <label className="checkline" key={i}>
                      <input
                        type="checkbox"
                        checked={checked.includes(i)}
                        onChange={(e) =>
                          pick(
                            e.target.checked
                              ? [...checked, i]
                              : checked.filter((n) => n !== i),
                          )
                        }
                      />
                      {v.text}
                    </label>
                  ),
              )}
              {aid && !items.some((v) => v.kind === "flashcard") && (
                <p>This material has no generated flashcards.</p>
              )}
              <button
                disabled={!checked.length}
                onClick={() =>
                  run(async () => {
                    const r = await request<{ added: number }>(
                      "/decks/" + did + "/cards",
                      "POST",
                      { artifact_id: Number(aid), indices: checked },
                    );
                    return r.added + " cards added. Existing cards were kept.";
                  })
                }
              >
                Add selected cards
              </button>
            </section>
            <section className="panel media-form">
              <h2>{editing ? "Edit card" : "Write a sourced card"}</h2>
              {!editing && (
                <>
                  <label>
                    Find a source passage
                    <input
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                    />
                  </label>
                  <button
                    disabled={!query.trim()}
                    onClick={() =>
                      run(async () => {
                        const res = await request<{ results: Hit[] }>(
                          "/knowledge/search",
                          "POST",
                          {
                            query,
                            mode: "keyword",
                            kinds: ["transcript", "document"],
                          },
                        );
                        results(res.results);
                        setSource("");
                        return res.results.length + " matching passages.";
                      })
                    }
                  >
                    Find passage
                  </button>
                  <label>
                    Card source
                    <select
                      value={source}
                      onChange={(e) => setSource(e.target.value)}
                    >
                      <option value="">Choose a passage</option>
                      {hits.map((h) => (
                        <option key={h.id} value={h.id}>
                          {h.title} · {h.excerpt.slice(0, 85)}
                        </option>
                      ))}
                    </select>
                  </label>
                </>
              )}
              <label>
                Question
                <input value={front} onChange={(e) => q(e.target.value)} />
              </label>
              <label>
                Answer
                <textarea value={back} onChange={(e) => a(e.target.value)} />
              </label>
              <label>
                Explanation
                <textarea
                  value={extra}
                  onChange={(e) => explain(e.target.value)}
                />
              </label>
              <label>
                Card tags
                <input
                  value={cardTags}
                  onChange={(e) => tagCard(e.target.value)}
                />
              </label>
              <div className="actions">
                <button
                  disabled={
                    !front.trim() || !back.trim() || (!editing && !source)
                  }
                  onClick={() =>
                    run(async () => {
                      const data = {
                        front,
                        back,
                        explanation: extra,
                        tags: tags(cardTags),
                      };
                      if (editing)
                        await request(
                          "/decks/" + did + "/cards/" + editing.id,
                          "PATCH",
                          data,
                        );
                      else
                        await request(
                          "/decks/" + did + "/cards/manual",
                          "POST",
                          {
                            ...data,
                            source_key: source,
                            revision_id: hits.find((h) => h.id === source)
                              ?.revision_id,
                          },
                        );
                      edit(null);
                      q("");
                      a("");
                      explain("");
                      tagCard("");
                      return "Card saved.";
                    })
                  }
                >
                  Save card
                </button>
                {editing && (
                  <button
                    onClick={() => {
                      edit(null);
                      q("");
                      a("");
                      explain("");
                      tagCard("");
                    }}
                  >
                    Discard edit
                  </button>
                )}
              </div>
            </section>
            <section className="panel media-form">
              <h2>Deck preview</h2>
              <div className="actions">
                {["apkg", "csv", "tsv"].map((fmt) => (
                  <button
                    disabled={!deck.cards.length}
                    key={fmt}
                    onClick={() =>
                      run(async () => {
                        await download("/decks/" + did + "/export/" + fmt);
                        return "Export ready.";
                      })
                    }
                  >
                    Export {fmt.toUpperCase()}
                  </button>
                ))}
              </div>
              {cards.map((c) => (
                <article className="study-item" key={c.id}>
                  <h3>{c.front}</h3>
                  <p>{c.back}</p>
                  <p>{c.explanation}</p>
                  {c.sources?.map((r, i) => (
                    <p key={i}>
                      {r.available === false ? (
                        <span>{sourceName(r)} · source removed</span>
                      ) : (
                        <Link to={sourceUrl(r)}>{sourceName(r)}</Link>
                      )}
                    </p>
                  ))}
                  <small>{c.tags?.join(" · ")}</small>
                  <details>
                    <summary>Review history ({c.review_count})</summary>
                    {c.history.map((r, i) => (
                      <p key={i}>
                        {new Date(r.at + "Z").toLocaleString()} · {r.outcome} ·
                        due {new Date(r.due + "Z").toLocaleString()}
                      </p>
                    ))}
                  </details>
                  <div className="actions">
                    <button onClick={() => fill(c)}>Edit card</button>
                    <button
                      onClick={() =>
                        confirm("Delete this card and its review history?") &&
                        run(async () => {
                          await request(
                            "/decks/" + did + "/cards/" + c.id,
                            "DELETE",
                          );
                          if (editing?.id === c.id) edit(null);
                          return "Card deleted.";
                        })
                      }
                    >
                      Delete card
                    </button>
                  </div>
                </article>
              ))}
            </section>
          </>
        )}
      </fieldset>
    </>
  );
}
