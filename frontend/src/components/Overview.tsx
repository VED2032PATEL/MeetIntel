import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { request } from "../services/api";
import {
  Clock3,
  Files,
  GraduationCap,
  Users,
  AudioLines,
  ListChecks,
  Layers3,
} from "lucide-react";
interface Data {
  recordings: number;
  hours: number;
  documents: number;
  lectures: number;
  meetings: number;
  transcriptions: number;
  pending: number;
  due_cards: number;
  upcoming: { id: number; title: string; due_day: string }[];
  recent_recordings: { id: number; title: string }[];
  recent_materials: { id: number; title: string; provider: string }[];
  whisper_ready: boolean;
  gemini_configured: boolean;
}
export function Overview({ change }: { change: string }) {
  const [d, set] = useState<Data | null>(null),
    [err, fail] = useState("");
  useEffect(() => {
    let active = true;
    request<Data>("/product/overview")
      .then((v) => {
        if (active) {
          set(v);
          fail("");
        }
      })
      .catch((e) => active && fail(e.message));
    return () => {
      active = false;
    };
  }, [change]);
  if (err) return <p role="alert">{err}</p>;
  if (!d) return <p>Loading workspace activity…</p>;
  const metrics = [
    [Clock3, "Recorded hours", d.hours.toFixed(2)],
    [Files, "Processed documents", d.documents],
    [GraduationCap, "Lectures", d.lectures],
    [Users, "Meetings", d.meetings],
    [AudioLines, "Transcribed recordings", d.transcriptions],
    [ListChecks, "Pending jobs", d.pending],
    [Layers3, "Cards due", d.due_cards],
  ] as const;
  return (
    <>
      <div className="metric-strip">
        {metrics.map(([Icon, k, v]) => (
          <div key={k}>
            <Icon size={16} />
            <span>{k}</span>
            <strong>{v}</strong>
          </div>
        ))}
      </div>
      <div className="overview-lists">
        {[
          [
            "Recent recordings",
            d.recent_recordings.map((r) => ({
              url: "/recordings/" + r.id,
              label: r.title,
            })),
          ],
          [
            "Recent study materials",
            d.recent_materials.map((r) => ({
              url: "/study-tools?artifact=" + r.id,
              label: r.title + " #" + r.id + " · " + r.provider,
            })),
          ],
          [
            "Upcoming tasks",
            d.upcoming.map((r) => ({
              url: "/tasks?task=" + r.id,
              label: r.title + " · " + r.due_day,
            })),
          ],
        ].map(([heading, rows]) => {
          const items = rows as { url: string; label: string }[];
          return (
            <section className="panel media-form" key={String(heading)}>
              <h2>{String(heading)}</h2>
              {!items.length ? (
                <p>No entries yet.</p>
              ) : (
                items.map((r) => (
                  <Link key={r.url} to={r.url}>
                    {r.label}
                  </Link>
                ))
              )}
            </section>
          );
        })}
      </div>
      <div className="actions runtime-summary">
        <span>
          Local Whisper ·{" "}
          {d.whisper_ready ? "weights ready" : "weights missing"}
        </span>
        <span>
          Gemini · {d.gemini_configured ? "key configured" : "key missing"}
        </span>
        <Link to="/study-tools/decks">Review flashcards</Link>
      </div>
    </>
  );
}
