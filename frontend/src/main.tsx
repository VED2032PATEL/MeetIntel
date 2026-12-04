import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import {Decks} from "./pages/Decks";
import {Tasks} from "./pages/Tasks";
import {UsageDashboard} from "./pages/UsageDashboard";
import { useWorkspace } from "./hooks/useWorkspace";
import { Dashboard } from "./pages/Dashboard";
import { Settings } from "./pages/Settings";
import { Documents } from "./pages/Documents";
import { Study } from "./pages/Study";
import { Knowledge } from "./pages/Knowledge";
import "./styles.css";
import "./live.css";
import { Upload } from "./pages/Upload";
import { Live } from "./pages/Live";
import { Library } from "./pages/Library";
import { RecordingDetail } from "./pages/RecordingDetail";



function App() {
  const { data, connection, refresh } = useWorkspace();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function act(action: () => Promise<unknown>) {
    setBusy(true); setError("");
    try { await action(); } catch (e) { setError(e instanceof Error ? e.message : "Request failed."); }
    finally { await refresh(); setBusy(false); }
  }
  const offline = <section className="panel empty-page"><h1>{connection === "connecting" ? "Connecting to workspace" : "Backend unavailable"}</h1>
    {connection !== "connecting" && <><p>Start the local backend and check the connection again.</p><button className="primary" onClick={() => void refresh()}>Check connection</button></>}</section>;
  return <Layout connection={connection}>{error && <p className="error" role="alert">{error}</p>}<Routes>
    <Route path="/" element={data ? <Dashboard data={data} act={act} busy={busy}/> : offline}/>
    <Route path="/upload" element={data ? <Upload/> : offline}/>
    <Route path="/live" element={<Live/>}/>
    <Route path="/recordings/:id" element={data ? <RecordingDetail/> : offline}/>
    <Route path="/settings" element={data ? <Settings d={data.diagnostics} act={act} busy={busy}/> : offline}/>
    <Route path="/recordings" element={data ? <Library/> : offline}/>
    <Route path="/documents" element={data ? <Documents/> : offline}/>
    <Route path="/study-tools" element={data ? <Study/> : offline}/>
    <Route path="/search" element={data ? <Knowledge/> : offline}/>
    <Route path="/study-tools/decks" element={data?<Decks/>:offline}/>
    <Route path="/tasks" element={data?<Tasks/>:offline}/>
    <Route path="/analytics" element={data?<UsageDashboard/>:offline}/>
    <Route path="*" element={<div className="panel empty-page"><h1>Page unavailable</h1><Link to="/">Return to dashboard</Link></div>}/>
  </Routes></Layout>;
}
createRoot(document.getElementById("root")!).render(<StrictMode><BrowserRouter><App/></BrowserRouter></StrictMode>);
