import { Link } from "react-router-dom";
import {Overview} from "../components/Overview";
import { Activity, AudioLines, Database, FileText, HardDrive, Layers3, ListChecks, ShieldCheck } from "lucide-react";
import type { Job, Workspace } from "../types/workspace";
import { changeJob, runCheck } from "../services/api";

export type Act = (action: () => Promise<unknown>) => void;

export function Dashboard({ data, act, busy }: { data: Workspace; act: Act; busy: boolean }) {
  const d = data.diagnostics;
  return <>
    <div className="page-head"><div><h1>Workspace overview</h1><p>Your library, processing activity and local runtime.</p></div></div>
    <section className="library-panel"><div className="panel-title"><div className="section-title"><Layers3/><h2>Knowledge library</h2></div></div>
      <div className="library-grid">{(["recordings", "documents"] as const).map(kind => {
        const Icon = kind === "recordings" ? AudioLines : FileText;
        return <Link className={"collection " + kind} to={"/" + kind} key={kind}><div className="collection-icon"><Icon size={24}/></div>
          <div><h3>{kind === "recordings" ? "Recordings" : "Documents"}</h3><p>{kind === "recordings" ? "Audio and video library" : "Lecture and meeting materials"}</p></div>
          <strong aria-label={data[kind].total + " " + kind}>{data[kind].total}</strong></Link>;
      })}</div>
    </section>
    <Overview change={data.jobs.map(j=>j.id+":"+j.state).join(",")}/>
    <div className="dashboard-grid">
      <section className="panel queue"><div className="panel-title"><div className="section-title"><ListChecks/><h2>Processing queue</h2></div></div>
        {data.jobs.length === 0 ? <div className="queue-empty"><div className="empty-symbol"><Layers3 size={27}/></div><h3>No processing jobs yet</h3><p>Run a database check to verify your workspace.</p></div>
        : <ol className="jobs">{data.jobs.map(job => <JobRow key={job.id} job={job} act={act} busy={busy}/>)}</ol>}
        <div className="queue-footer"><button className="primary" disabled={busy} onClick={() => act(runCheck)}><Activity size={16}/>Run database check</button></div>
      </section>
      <section className="panel"><div className="panel-title"><div className="section-title"><HardDrive/><h2>Local runtime</h2></div></div>
        <dl className="details"><div><dt>Provider mode</dt><dd className="capitalize">{d.mode}</dd></div><div><dt>Worker</dt><dd>{d.worker_online ? "Ready" : "Unavailable"}</dd></div><div><dt>Database</dt><dd>SQLite · {d.journal.toUpperCase()}</dd></div><div><dt>Local job capacity</dt><dd>{d.local_slots} at a time</dd></div></dl>
        <Link to="/settings" className="panel-link"><ShieldCheck size={16}/>Privacy settings</Link>
      </section>
    </div>
  </>;
}

function JobRow({ job, act, busy }: { job: Job; act: Act; busy: boolean }) {
  const running = job.state === "queued" || job.state === "processing";
  const retry = ["failed", "interrupted", "cancelled"].includes(job.state) && job.attempts < job.max_attempts;
  return <li><Database size={17}/><div><strong>{job.kind === "database_check" ? "Database check" : job.kind}</strong>
    <small>Job {job.id} · {job.progress}% · {job.state}</small>{job.error && <small>{job.error}</small>}</div>
    {(running || retry) && <button className="link" disabled={busy} onClick={() => act(() => changeJob(job.id, running ? "cancel" : "retry"))}>{running ? "Cancel" : "Retry"}</button>}</li>;
}
