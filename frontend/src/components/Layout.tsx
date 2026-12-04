import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { ChevronRight, Menu, Monitor, X } from "lucide-react";
import { links, sections } from "./navigation";

export function Layout({ children, connection }: { children: ReactNode; connection: string }) {
  const [open, setOpen] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const location = useLocation();
  const page = links.find(link => link.path === location.pathname)?.label || (location.pathname.startsWith("/recordings/") ? "Recording" : "Page unavailable");
  useEffect(() => { document.title = page + " · MeetIntel"; setOpen(false); }, [page]);
  useEffect(() => {
    function escape(e: KeyboardEvent) {
      if (e.key === "Escape" && open) { setOpen(false); toggle.current?.focus(); }
    }
    document.addEventListener("keydown", escape);
    return () => document.removeEventListener("keydown", escape);
  }, [open]);
  return <div className="shell">
    <a className="skip" href="#main">Skip to content</a>
    <aside className={open ? "sidebar open" : "sidebar"} id="navigation">
      <NavLink to="/" className="brand" aria-label="MeetIntel dashboard"><img src="/mark.svg" alt="" /><span className="wordmark">Meet<span>Intel</span></span></NavLink>
      <nav aria-label="Main navigation">{sections.map(section => <div className="nav-group" key={section.name}>
        <p>{section.name}</p>{section.links.map(({ path, label, icon: Icon }) =>
          <NavLink end to={path} key={path} onClick={() => setOpen(false)}><Icon size={18} aria-hidden="true"/>{label}</NavLink>)}
      </div>)}</nav>
      <div className="side-foot"><Monitor size={17}/> Local workspace</div>
    </aside>
    <div className="stage"><header className="topbar">
      <button className="mobile-toggle" aria-label={open ? "Close navigation" : "Open navigation"} aria-expanded={open} aria-controls="navigation" ref={toggle} onClick={() => setOpen(!open)}>{open ? <X/> : <Menu/>}</button>
      <div className="crumb">Workspace <ChevronRight size={14}/> <strong>{page}</strong></div>
      <div className={"connection " + connection} role="status"><i/>{connection === "connected" ? "Backend connected" : connection === "connecting" ? "Connecting" : "Backend unavailable"}</div>
    </header><main id="main" tabIndex={-1}>{children}</main></div>
  </div>;
}
