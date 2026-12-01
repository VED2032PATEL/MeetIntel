import { AudioLines, FileText } from "lucide-react";
import type { Library } from "../types/workspace";
import { Link } from "react-router-dom";

export function Collection({ kind, library }: { kind: "recordings" | "documents"; library: Library }) {
  const audio = kind === "recordings";
  const Icon = audio ? AudioLines : FileText;
  return <><div className="page-head"><div><h1>{audio ? "Recordings" : "Documents"}</h1><p>{audio ? "Audio and video in your local library." : "Lecture and meeting materials in your local library."}</p></div></div>
    <section className="panel">{library.items.length ? <><div className="panel-title"><h2>Latest {kind}</h2></div><ul className="library-list">{library.items.map(item =>
      <li key={item.id}><Icon size={18}/><strong>{audio?<Link to={"/recordings/"+item.id}>{item.title}</Link>:item.title}</strong><small>{item.created_at.slice(0,10)}</small></li>)}</ul></>
    : <div className="empty-page"><div className="empty-symbol"><Icon/></div><h2>No {kind} yet</h2>{audio?<Link className="panel-link" to="/upload">Upload a recording</Link>:<p>PDF and PowerPoint import is planned for a later phase.</p>}</div>}</section></>;
}
