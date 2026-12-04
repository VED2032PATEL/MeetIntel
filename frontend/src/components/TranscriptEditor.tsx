import { useEffect, useState } from "react";
import {useSearchParams} from "react-router-dom";
import { request } from "../services/api";
import {
  timecode,
  type Transcript,
  type Segment,
} from "../services/recordings";

function highlight(text: string, q: string) {
  if (!q.trim()) return text;
  const parts = [];
  let cursor = 0,
    index;
  while (
    (index = text.toLocaleLowerCase().indexOf(q.toLocaleLowerCase(), cursor)) >=
    0
  ) {
    parts.push(
      text.slice(cursor, index),
      <mark key={index}>{text.slice(index, index + q.length)}</mark>,
    );
    cursor = index + q.length;
  }
  return [...parts, text.slice(cursor)];
}
export function TranscriptEditor({
  id,
  tr,
  now,
  seek,
  refresh,
}: {
  id: number;
  tr: Transcript;
  now: number;
  seek: (ms: number) => void;
  refresh: () => Promise<void>;
}) {
  const [versions, setVersions] = useState<{ number: number; note: string }[]>(
      [],
    ),
    [old, setOld] = useState<Transcript | null>(null);
  const [query, setQuery] = useState(""),
    [edit, setEdit] = useState<Segment[] | null>(null),
    [msg, setMsg] = useState(""),
    [count, setCount] = useState("");
  const [busy, setBusy] = useState(false);
  const [speaker, setSpeaker] = useState(""),
    [name, setName] = useState("");
  const [params]=useSearchParams();const sourceRevision=params.get("rev");
  const selected = old || tr;
  const names = [
    ...new Set([
      ...selected.segments
        .map((s) => s.speaker)
        .filter((s): s is string => !!s),
      ...Object.keys(selected.speaker_activity?.speaking_ms || {}),
    ]),
  ];
  useEffect(() => {
    let active = true;
    setOld(null);
    setEdit(null);
    request<typeof versions>("/recordings/" + id + "/revisions")
      .then((v) => {
        if (active) setVersions(v);
        const revision=Number(sourceRevision);
        if(revision>0 && revision!==tr.revision){
          return request<Transcript>("/recordings/"+id+"/revisions/"+revision).then(result=>{if(active)setOld(result)});
        }
      })
      .catch((e) => setMsg(e.message));
    return () => {
      active = false;
    };
  }, [id, tr.revision,sourceRevision]);
  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setMsg("");
    try {
      await fn();
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const patch = (i: number, key: "speaker" | "text", value: string) =>
    setEdit((rs) => rs!.map((r, j) => (i === j ? { ...r, [key]: value } : r)));
  return (
    <>
      <div className="live-fields">
        <label>
          Find in transcript
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <label>
          Revision history
          <select
            value={selected.revision}
            disabled={!!edit || busy}
            onChange={(e) => {
              const n = Number(e.target.value);
              void act(async () =>
                setOld(
                  n === tr.revision
                    ? null
                    : await request<Transcript>(
                        "/recordings/" + id + "/revisions/" + n,
                      ),
                ),
              );
            }}
          >
            {versions.map((v) => (
              <option key={v.number} value={v.number}>
                {v.number} · {v.note}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="actions">
        {!old && !edit && (
          <button onClick={() => setEdit(tr.segments.map((s) => ({ ...s })))}>
            Edit transcript
          </button>
        )}
        {edit && (
          <>
            <button
              disabled={busy}
              className="primary"
              onClick={() =>
                void act(async () => {
                  const edits = edit.filter(
                    (s, i) =>
                      s.text !== tr.segments[i].text ||
                      s.speaker !== tr.segments[i].speaker,
                  );
                  if (edits.length)
                    await request("/recordings/" + id + "/revisions", "POST", {
                      revision: tr.revision,
                      edits,
                    });
                  setEdit(null);
                  await refresh();
                })
              }
            >
              Save revision
            </button>
            <button onClick={() => setEdit(null)}>Discard changes</button>
          </>
        )}
        {selected.status === "completed" &&
          selected.segments.length > 0 &&
          (["srt", "vtt", "txt"] as const).map((fmt) => (
            <a
              key={fmt}
              href={
                "/api/recordings/" +
                id +
                "/subtitles/" +
                fmt +
                "?revision=" +
                selected.revision
              }
              download
            >
              {fmt.toUpperCase()}
            </a>
          ))}
      </div>
      {msg && <p role="status">{msg}</p>}
      <ol className="transcript">
        {(edit || selected.segments).map((s, i) => (
          <li
            key={s.id}
            className={now >= s.start_ms && now < s.end_ms ? "current" : ""}
          >
            <button
              className="timestamp"
              aria-label={"Seek to " + timecode(s.start_ms)}
              onClick={() => seek(s.start_ms)}
            >
              {timecode(s.start_ms)}
            </button>
            {edit ? (
              <div>
                <label>
                  Speaker
                  <input
                    value={s.speaker || ""}
                    maxLength={100}
                    onChange={(e) => patch(i, "speaker", e.target.value)}
                  />
                </label>
                <label>
                  Segment text
                  <textarea
                    value={s.text}
                    onChange={(e) => patch(i, "text", e.target.value)}
                  />
                </label>
              </div>
            ) : (
              <div>
                {s.speaker ? (
                  <strong>{s.speaker} </strong>
                ) : selected.speaker_activity ? (
                  <small>Uncertain speaker </small>
                ) : null}
                {highlight(s.text, query)}
              </div>
            )}
          </li>
        ))}
      </ol>
      <details>
        <summary>Speaker activity</summary>
        {selected.speaker_activity && (
          <ul>
            {Object.entries(selected.speaker_activity.speaking_ms).map(
              ([name, ms]) => (
                <li key={name}>
                  {name} · {(ms / 1000).toFixed(1)} s
                  <details>
                    <summary>Activity intervals</summary>
                    {selected.speaker_activity!.intervals[name].map(
                      ([a, b]) => (
                        <button key={a} onClick={() => seek(a)}>
                          {timecode(a)} – {timecode(b)}
                        </button>
                      ),
                    )}
                  </details>
                </li>
              ),
            )}
          </ul>
        )}
        {!old && !edit && names.length > 0 && (
          <div className="live-fields">
            <label>
              Speaker to rename
              <select
                value={speaker}
                onChange={(e) => setSpeaker(e.target.value)}
              >
                <option value="">Select speaker</option>
                {names.map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            <label>
              New speaker name
              <input
                value={name}
                maxLength={100}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <button
              disabled={busy || !speaker || !name.trim()}
              onClick={() =>
                void act(async () => {
                  await request(
                    "/recordings/" + id + "/speakers/rename",
                    "POST",
                    { revision: tr.revision, old: speaker, name },
                  );
                  setSpeaker("");
                  setName("");
                  await refresh();
                })
              }
            >
              Rename throughout transcript
            </button>
          </div>
        )}
        {!old && (
          <>
            <label>
              Known speaker count (optional)
              <input
                type="number"
                min="1"
                max="100"
                value={count}
                onChange={(e) => setCount(e.target.value)}
              />
            </label>
            <button
              disabled={busy || !!edit}
              onClick={() =>
                void act(async () => {
                  const r = await request<{ message?: string }>(
                    "/recordings/" + id + "/diarization",
                    "POST",
                    {
                      revision: tr.revision,
                      count: count ? Number(count) : null,
                    },
                  );
                  setMsg(r.message || "Speaker diarization queued.");
                  await refresh();
                })
              }
            >
              Assign speakers
            </button>
          </>
        )}
      </details>
    </>
  );
}
