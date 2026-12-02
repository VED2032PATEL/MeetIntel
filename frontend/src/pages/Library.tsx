import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { request } from "../services/api";
import { timecode } from "../services/recordings";

interface Entry {
  id: number;
  title: string;
  folder: string;
  tags: string[];
  favourite: boolean;
  cloud_authorized: boolean;
  metadata: { mode?: string };
  created_at: string;
  language: string | null;
  provider: string | null;
  duration_ms: number | null;
}
const preferenceKey = "meetintel.library.filters";
function savedFilters(): Record<string, string> {
  try {
    const saved = JSON.parse(localStorage.getItem(preferenceKey) || "{}");
    return Object.fromEntries(
      Object.entries(saved).filter(
        (entry): entry is [string, string] => typeof entry[1] === "string",
      ),
    );
  } catch {
    return {};
  }
}

export function Library() {
  const [rows, setRows] = useState<Entry[]>([]),
    [error, setError] = useState(""),
    [loaded, setLoaded] = useState(false);
  const [filter, setFilter] = useState(savedFilters),
    [editing, setEditing] = useState<Entry | null>(null),
    [tagInput, setTagInput] = useState("");
  useEffect(() => {
    let active = true;
    async function load() {
      const all: Entry[] = [];
      for (;;) {
        const batch = await request<Entry[]>(
          "/catalog?limit=200&offset=" + all.length,
        );
        all.push(...batch);
        if (batch.length < 200 || !active) break;
      }
      if (active) {
        setRows(all);
        setLoaded(true);
      }
    }
    void load().catch((e) => setError(e.message));
    return () => {
      active = false;
    };
  }, []);
  useEffect(() => {
    try {
      localStorage.setItem(preferenceKey, JSON.stringify(filter));
    } catch {
      // Restricted browser storage still permits filtering the current view.
    }
  }, [filter]);
  const change = (key: string, v: string) =>
    setFilter((f) => ({ ...f, [key]: v }));
  async function save(row: Entry) {
    try {
      await request("/recordings/" + row.id + "/organization", "PUT", row);
      setRows((rs) => rs.map((r) => (r.id === row.id ? row : r)));
      setEditing(null);
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }
  const visible = rows
    .filter(
      (r) =>
        (!filter.title ||
          r.title.toLowerCase().includes(filter.title.toLowerCase())) &&
        (!filter.favourite || r.favourite) &&
        (!filter.folder || r.folder === filter.folder) &&
        (!filter.tag || r.tags.includes(filter.tag)) &&
        (!filter.language || r.language === filter.language) &&
        (!filter.type || r.metadata.mode === filter.type) &&
        (!filter.provider || r.provider === filter.provider) &&
        (!filter.from || r.created_at.slice(0, 10) >= filter.from) &&
        (!filter.to || r.created_at.slice(0, 10) <= filter.to) &&
        (!filter.min || (r.duration_ms ?? -1) >= Number(filter.min) * 60000) &&
        (!filter.max ||
          (r.duration_ms != null &&
            r.duration_ms <= Number(filter.max) * 60000)) &&
        (!filter.privacy ||
          r.cloud_authorized === (filter.privacy === "Cloud authorized")),
    )
    .sort((a, b) =>
      filter.sort === "Title"
        ? a.title.localeCompare(b.title)
        : filter.sort === "Duration"
          ? (b.duration_ms || 0) - (a.duration_ms || 0)
          : filter.sort === "Oldest"
            ? a.id - b.id
            : b.id - a.id,
    );
  function select(
    label: string,
    key: string,
    values: (string | null | undefined)[],
  ) {
    return (
      <label>
        {label}
        <select
          value={filter[key] || ""}
          onChange={(e) => change(key, e.target.value)}
        >
          <option value="">{key === "sort" ? "Newest" : "All"}</option>
          {[...new Set(values.filter(Boolean))].map((v) => (
            <option key={v} value={v!}>
              {v}
            </option>
          ))}
        </select>
      </label>
    );
  }
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Recordings</h1>
          <p>Audio and video in your local library.</p>
        </div>
        <Link className="panel-link" to="/upload">
          Upload a recording
        </Link>
      </div>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <section className="panel media-form">
        <div className="live-fields">
          <label>
            Find a recording
            <input
              value={filter.title || ""}
              onChange={(e) => change("title", e.target.value)}
            />
          </label>
          {select("Sort by", "sort", ["Oldest", "Duration", "Title"])}
          <label>
            <input
              type="checkbox"
              checked={!!filter.favourite}
              onChange={(e) => change("favourite", e.target.checked ? "1" : "")}
            />{" "}
            Favourites only
          </label>
        </div>
        <details>
          <summary>Library filters</summary>
          <div className="live-fields">
            {select(
              "Folder",
              "folder",
              rows.map((r) => r.folder),
            )}
            {select(
              "Tag",
              "tag",
              rows.flatMap((r) => r.tags),
            )}
            {select(
              "Language",
              "language",
              rows.map((r) => r.language),
            )}
            {select(
              "Recording type",
              "type",
              rows.map((r) => r.metadata.mode),
            )}
            {select(
              "Provider",
              "provider",
              rows.map((r) => r.provider),
            )}
            {select("Privacy permission", "privacy", [
              "Cloud authorized",
              "No recorded cloud authorization",
            ])}
            {(["from", "to", "min", "max"] as const).map((key, i) => (
              <label key={key}>
                {
                  [
                    "From date",
                    "Through date",
                    "Minimum minutes",
                    "Maximum minutes",
                  ][i]
                }
                <input
                  type={i < 2 ? "date" : "number"}
                  min="0"
                  value={filter[key] || ""}
                  onChange={(e) => change(key, e.target.value)}
                />
              </label>
            ))}
          </div>
          <button onClick={() => setFilter({})}>Clear filters</button>
        </details>
      </section>
      <section className="panel media-form">
        {!visible.length && (
          <h2>
            {loaded
              ? rows.length
                ? "No matching recordings"
                : "No recordings yet"
              : "Loading library…"}
          </h2>
        )}
        {visible.map((r) => (
          <article className="library-entry" key={r.id}>
            <div>
              <Link to={"/recordings/" + r.id}>{r.title}</Link>
              <p>
                {[
                  r.created_at.slice(0, 10),
                  r.duration_ms ? timecode(r.duration_ms) : "",
                  r.folder,
                  ...r.tags,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            </div>
            <div className="actions">
              <button
                aria-pressed={r.favourite}
                onClick={() => void save({ ...r, favourite: !r.favourite })}
              >
                {r.favourite ? "Favourited" : "Favourite"}
              </button>
              <button
                onClick={() => {
                  setEditing({ ...r });
                  setTagInput(r.tags.join(", "));
                }}
              >
                Organize
              </button>
            </div>
          </article>
        ))}
      </section>
      {editing && (
        <form
          className="panel media-form"
          onSubmit={(e) => {
            e.preventDefault();
            void save({
              ...editing,
              tags: [
                ...new Set(
                  tagInput
                    .split(",")
                    .map((s) => s.trim())
                    .filter(Boolean),
                ),
              ],
            });
          }}
        >
          <h2>Organize recording</h2>
          <label>
            Title
            <input
              required
              maxLength={200}
              value={editing.title}
              onChange={(e) =>
                setEditing({ ...editing, title: e.target.value })
              }
            />
          </label>
          <label>
            Folder
            <input
              maxLength={100}
              value={editing.folder}
              onChange={(e) =>
                setEditing({ ...editing, folder: e.target.value })
              }
            />
          </label>
          <label>
            Tags (comma separated)
            <input
              value={tagInput}
              onChange={(e) => setTagInput(e.target.value)}
            />
          </label>
          <div className="actions">
            <button className="primary">Save changes</button>
            <button type="button" onClick={() => setEditing(null)}>
              Cancel
            </button>
          </div>
        </form>
      )}
    </>
  );
}
