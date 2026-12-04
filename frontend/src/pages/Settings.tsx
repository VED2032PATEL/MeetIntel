import {ProductSettings} from "../components/ProductSettings";
import {Link} from "react-router-dom";
import { ShieldCheck, Cpu } from "lucide-react";
import { setGrant } from "../services/api";
import { ProviderCleanup } from "../components/ProviderCleanup";
import type { Diagnostics, Scope } from "../types/workspace";
import type { Act } from "./Dashboard";

const scopes: Record<Scope, string> = { text: "Transcript text", audio: "Recorded audio", live_audio: "Live microphone audio", documents: "Extracted document content" };
export function Settings({ d, act, busy }: { d: Diagnostics; act: Act; busy: boolean }) {
  return <><div className="page-head"><div><h1>Settings</h1><p>Review local configuration and manage consent for cloud processing.</p></div></div>
    <section className="panel"><div className="panel-title"><div className="section-title"><ShieldCheck/><h2>Cloud permissions</h2></div></div>
    <p className="inset">The backend configuration sets the allowed data types. Each permitted type also needs your consent. Offline mode keeps all processing local.</p>
    <div className="grant-list">{(Object.keys(scopes) as Scope[]).map(scope => {
      const p = d.permissions[scope];
      return <label key={scope}><span>{scopes[scope]}<small>{p.enabled ? "Allowed by configuration" : "Disabled in backend configuration"}</small></span>
        <input type="checkbox" checked={p.granted} disabled={busy || (!p.enabled && !p.granted)} onChange={e => { const allow = e.target.checked; act(() => setGrant(scope, allow)); }}/></label>;
    })}</div></section>
    <section className="panel"><div className="panel-title"><div className="section-title"><Cpu/><h2>Runtime diagnostics</h2></div></div>
    <dl className="details">{Object.entries({"Provider mode": d.mode, Python: d.python, SQLite: d.sqlite, "Schema revision": d.revision, "Foreign keys": d.foreign_keys ? "Enforced" : "Disabled", "Gemini key": d.key_configured ? "Configured" : "Missing", "Cloud processing": d.cloud_enabled ? "Enabled" : "Disabled", "Free-tier project": d.free_tier_confirmed ? "Confirmed by operator" : "Unconfirmed", "Faster Whisper package": d.whisper_installed ? "Installed" : "Optional · absent"}).map(([k,v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></section>
    <ProductSettings/><Link to="/analytics">Open provider usage</Link>
    <ProviderCleanup/>
  </>;
}
