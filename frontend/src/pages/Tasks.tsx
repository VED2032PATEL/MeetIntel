import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { request } from "../services/api";
import {
  download,
  preferences,
  sourceUrl,
  sourceName,
  type Task,
} from "../services/product";

const empty = {
  title: "",
  description: "",
  owner: "",
  original_date: "",
  due_day: "",
  clock: "",
  timezone: "Asia/Kolkata",
  date_confirmed: false,
  priority: "",
};
const pad = (n: number) => String(n).padStart(2, "0");
export function Tasks({ source }: { source?: string }) {
  const [params] = useSearchParams(),
    [rows, setRows] = useState<Task[]>([]),
    [view, tab] = useState("All"),
    [selected, select] = useState<number[]>([]);
  const [scope, setScope] = useState(source || params.get("source") || ""),
    [date, day] = useState(""),
    [month, setMonth] = useState(() => {
      const d = new Date();
      return d.getFullYear() + "-" + pad(d.getMonth() + 1);
    });
  const [form, setForm] = useState(empty),
    [id, edit] = useState(0),
    [tz, setTz] = useState(empty.timezone),
    [include, setInclude] = useState(false),
    [duration, minutes] = useState("");
  const [busy, wait] = useState(false),
    [err, fail] = useState(""),
    [success, info] = useState("");
  async function refresh() {
    setRows(await request<Task[]>("/tasks"));
  }
  useEffect(() => {
    const t = rows.find((t) => t.id === Number(params.get("task")));
    if (t) open(t);
  }, [rows.length, params]);
  useEffect(() => {
    Promise.all([
      refresh(),
      preferences().then((p) => {
        setTz(p.app_timezone);
        setForm((f) => ({ ...f, timezone: p.app_timezone }));
      }),
    ]).catch((e) => fail(e.message));
  }, []);
  function reset() {
    edit(0);
    setForm({ ...empty, timezone: tz });
  }
  function open(t: Task) {
    edit(t.id);
    setForm({
      title: t.title,
      description: t.description,
      owner: t.owner,
      original_date: t.original_date,
      due_day: t.due_day || "",
      clock: t.clock || "",
      timezone: t.timezone,
      date_confirmed: t.date_confirmed,
      priority: t.priority,
    });
  }
  async function run(fn: () => Promise<string>) {
    wait(true);
    fail("");
    info("");
    try {
      const m = await fn();
      await refresh();
      info(m);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  const sources = new Map<string, string>();
  const key = (r: Task["sources"][0]) =>
    r.document_id ? "document-" + r.document_id : "recording-" + r.recording_id;
  for (const t of rows) for (const r of t.sources) sources.set(key(r), r.title);
  const scoped = rows.filter(
    (t) => !scope || t.sources.some((r) => key(r) === scope),
  );
  const visible = scoped
    .filter(
      (t) =>
        (!date || date === t.due_day) &&
        (view === "All" ||
          (view === "Calendar" &&
            t.status === "accepted" &&
            t.date_confirmed &&
            t.due_day?.startsWith(month)) ||
          (view === "Upcoming" && t.timing === "upcoming") ||
          (view === "Overdue" && t.timing === "overdue") ||
          (view === "Completed" && t.completed) ||
          (view === "Suggestions" && t.status === "suggested") ||
          (view === "Rejected" && t.status === "rejected")),
    )
    .sort((a, b) => (a.due_day || "9999").localeCompare(b.due_day || "9999"));
  const picked = visible
    .filter((t) => selected.includes(t.id) && t.status === "accepted")
    .map((t) => t.id);
  const [year, mo] = month.split("-").map(Number),
    offset = new Date(year, mo - 1, 1).getDay(),
    days = new Date(year, mo, 0).getDate();
  const active = rows.find((t) => t.id === id);
  const update = (k: keyof typeof empty, v: string | boolean) =>
    setForm((f) => ({
      ...f,
      [k]: v,
      ...(["due_day", "clock", "timezone"].includes(k)
        ? { date_confirmed: false }
        : {}),
    }));
  async function exporting(fmt: string, upcoming = false) {
    await download("/tasks/export/" + fmt, {
      ids: upcoming
        ? scope
          ? scoped.filter((t) => t.timing === "upcoming").map((t) => t.id)
          : []
        : picked,
      upcoming: upcoming && !scope,
      include_source: include,
      duration: duration ? Number(duration) : null,
    });
    return "Export ready.";
  }
  return (
    <>
      <header className="page-head">
        <div>
          <h1>Tasks</h1>
          <p>
            Review commitments and deadlines before adding them to your
            calendar.
          </p>
        </div>
      </header>
      {err && (
        <p role="alert" className="error">
          {err}
        </p>
      )}
      {success && (
        <p role="status" className="notice">
          {success}
        </p>
      )}
      <fieldset disabled={busy} className="product-fields">
        <section className="panel media-form">
          <div className="actions">
            {[
              "All",
              "Suggestions",
              "Upcoming",
              "Overdue",
              "Completed",
              "Rejected",
              "Calendar",
            ].map((v) => (
              <button
                key={v}
                aria-pressed={v === view}
                onClick={() => {
                  tab(v);
                  day("");
                  select([]);
                }}
              >
                {v}
              </button>
            ))}
          </div>
          <div className="live-fields">
            <label>
              Filter tasks by source
              <select
                value={scope}
                onChange={(e) => {
                  setScope(e.target.value);
                  select([]);
                }}
              >
                <option value="">All sources</option>
                {scope && !sources.has(scope) && <option>{scope}</option>}
                {[...sources].map(([k, v]) => (
                  <option value={k} key={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Filter by due date
              <input
                type="date"
                value={date}
                onChange={(e) => day(e.target.value)}
              />
            </label>
          </div>
          <button
            onClick={() =>
              run(async () => {
                const r = await request<{ added: number }>(
                  "/tasks/suggestions",
                  "POST",
                  {},
                  120000,
                );
                tab("Suggestions");
                day("");
                return r.added + " new suggestions found.";
              })
            }
          >
            Find grounded suggestions
          </button>
          {view === "Calendar" && (
            <>
              <label>
                Calendar month
                <input
                  type="month"
                  value={month}
                  onChange={(e) => {
                    if (e.target.value) setMonth(e.target.value);
                    day("");
                  }}
                />
              </label>
              <div className="month-grid">
                {["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((d) => (
                  <small key={d}>{d}</small>
                ))}
                {Array.from({ length: offset }, (_, i) => (
                  <span key={"s" + i} />
                ))}
                {Array.from({ length: days }, (_, i) => {
                  const d = month + "-" + pad(i + 1),
                    n = scoped.filter(
                      (t) =>
                        t.due_day === d &&
                        t.status === "accepted" &&
                        t.date_confirmed,
                    ).length;
                  return (
                    <button
                      aria-label={d + ", " + n + " confirmed tasks"}
                      aria-pressed={date === d}
                      key={d}
                      onClick={() => day(date === d ? "" : d)}
                    >
                      {i + 1}
                      {n > 0 && <strong>{n}</strong>}
                    </button>
                  );
                })}
              </div>
            </>
          )}
          {!visible.length && <p>No tasks match this view.</p>}
          {visible.map((t) => (
            <article className="study-item" key={t.id}>
              <div className="actions">
                {t.status === "accepted" && (
                  <input
                    aria-label={"Select " + t.title + " for export"}
                    type="checkbox"
                    checked={selected.includes(t.id)}
                    onChange={(e) =>
                      select(
                        e.target.checked
                          ? [...selected, t.id]
                          : selected.filter((v) => v !== t.id),
                      )
                    }
                  />
                )}
                <h3>{t.title}</h3>
              </div>
              <p>
                {t.status} · {t.completed ? "completed" : t.timing || "open"}
                {t.owner && " · " + t.owner}
                {t.priority && " · " + t.priority + " priority"}
              </p>
              <p>
                {t.original_date && "Original date: " + t.original_date + " · "}
                {t.due_day || "No due date"} {t.clock}{" "}
                {t.due_day &&
                  (t.date_confirmed ? " · confirmed" : " · needs confirmation")}
              </p>
              {t.description && <p>{t.description}</p>}
              {t.sources.map((r, i) => (
                <p key={i}>
                  {r.available === false ? (
                    <span>{sourceName(r)} · source removed</span>
                  ) : (
                    <Link to={sourceUrl(r)}>{sourceName(r)}</Link>
                  )}
                </p>
              ))}
              <div className="actions">
                <button onClick={() => open(t)}>Edit task</button>
                {(t.status === "accepted"
                  ? [t.completed ? "reopen" : "complete"]
                  : t.status === "rejected"
                    ? ["accept"]
                    : ["accept", "reject"]
                ).map((v) => (
                  <button
                    key={v}
                    onClick={() =>
                      run(async () => {
                        await request("/tasks/" + t.id + "/state/" + v, "POST");
                        return "Task updated.";
                      })
                    }
                  >
                    {v[0].toUpperCase() + v.slice(1)}
                  </button>
                ))}
                <button
                  onClick={() =>
                    confirm("Delete this task?") &&
                    run(async () => {
                      await request("/tasks/" + t.id, "DELETE");
                      if (id === t.id) reset();
                      return "Task deleted.";
                    })
                  }
                >
                  Delete task
                </button>
              </div>
            </article>
          ))}
        </section>
        <div className="product-grid">
          <section className="panel media-form">
            <h2>{id ? "Edit task" : "Create task"}</h2>
            {(
              [
                "title",
                "description",
                "owner",
                "original_date",
                "due_day",
                "clock",
                "timezone",
              ] as const
            ).map((k, i) => (
              <label key={k}>
                {
                  [
                    "Task title",
                    "Description",
                    "Owner",
                    "Original date expression",
                    "Due date",
                    "Local time",
                    "Timezone",
                  ][i]
                }
                <input
                  value={form[k]}
                  readOnly={k === "original_date" && !!active?.sources.length}
                  type={
                    k === "due_day" ? "date" : k === "clock" ? "time" : "text"
                  }
                  onChange={(e) => update(k, e.target.value)}
                />
              </label>
            ))}
            <label>
              Priority
              <select
                value={form.priority}
                onChange={(e) => update("priority", e.target.value)}
              >
                <option value="">Unassigned</option>
                {["low", "normal", "high"].map((p) => (
                  <option key={p}>{p}</option>
                ))}
              </select>
            </label>
            <label className="checkline">
              <input
                type="checkbox"
                disabled={!form.due_day}
                checked={form.date_confirmed}
                onChange={(e) => update("date_confirmed", e.target.checked)}
              />
              I confirm the displayed date, time and timezone for calendar
              export.
            </label>
            <div className="actions">
              <button
                className="primary"
                disabled={!form.title.trim()}
                onClick={() =>
                  run(async () => {
                    await request(
                      id ? "/tasks/" + id : "/tasks",
                      id ? "PATCH" : "POST",
                      {
                        ...form,
                        due_day: form.due_day || null,
                        clock: form.clock || null,
                      },
                    );
                    reset();
                    return "Task saved.";
                  })
                }
              >
                Save task
              </button>
              {id > 0 && <button onClick={reset}>Discard changes</button>}
            </div>
          </section>
          <section className="panel media-form">
            <h2>Export reviewed tasks</h2>
            <p>{picked.length} selected in this view</p>
            <label className="checkline">
              <input
                type="checkbox"
                checked={include}
                onChange={(e) => setInclude(e.target.checked)}
              />
              Include source references
            </label>
            <label>
              Timed event duration (optional minutes)
              <input
                type="number"
                min={1}
                max={1440}
                value={duration}
                onChange={(e) => minutes(e.target.value)}
              />
            </label>
            <div className="actions">
              {["csv", "json", "ics"].map((fmt) => (
                <button
                  key={fmt}
                  disabled={!picked.length}
                  onClick={() => run(() => exporting(fmt))}
                >
                  Export {fmt.toUpperCase()}
                </button>
              ))}
            </div>
            <button onClick={() => run(() => exporting("ics", true))}>
              Export all confirmed upcoming events
            </button>
            <p>
              Import the downloaded ICS file into your calendar. Later edits
              stay in MeetIntel.
            </p>
          </section>
        </div>
      </fieldset>
    </>
  );
}
