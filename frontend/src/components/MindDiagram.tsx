import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { request } from "../services/api";
export interface Hit {
  id: string;
  kind: string;
  title: string;
  excerpt: string;
  score: number;
  recording_id?: number;
  document_id?: number;
  start_ms?: number;
  page_number?: number;
  page_kind?: string;
  revision_id: number;
  revision_number?: number;
}
export function Citation({ h }: { h: Hit }) {
  const href = h.document_id
    ? "/documents?d=" +
      h.document_id +
      "&r=" +
      h.revision_id +
      "&p=" +
      (h.page_number || 1)
    : "/recordings/" +
      h.recording_id +
      "?ms=" +
      (h.start_ms || 0) +
      (h.revision_number ? "&rev=" + h.revision_number : "");
  return (
    <Link to={href}>
      {h.title}
      {h.page_number
        ? " · " + (h.page_kind || "page") + " " + h.page_number
        : h.start_ms != null
          ? " · " + (h.start_ms / 1000).toFixed(1) + " s"
          : ""}
    </Link>
  );
}
interface Topic {
  id: string;
  label: string;
  description: string;
  parent: string | null;
  relation: string;
  cites: string[];
}
export interface MapData {
  id: number;
  graph_id: string;
  topic: string;
  provider: string;
  model: string;
  fallback_reason?: string;
  nodes: Topic[];
  cross_links: { origin: string; target: string; label: string }[];
  citations: Hit[];
  outdated?: boolean;
  passages_considered: number;
  total_passages?: number;
  scope: Scope;
  chapter_artifact?: number;
  chapter_index?: number;
}
export interface Scope {
  recordings: number[];
  documents: number[];
  attached: boolean;
  folder_id: number | null;
}
const plain = (s: string) =>
  s
    .normalize("NFC")
    .replace(/[^\p{L}\p{M}\p{N} -]/gu, " ")
    .replace(/\s+/g, " ")
    .trim() || "Topic";
export function syntax(map: MapData, hidden: Set<string>) {
  const ids = new Map(map.nodes.map((n, i) => [n.id, "N" + i])),
    visible = (id: string) => !hidden.has(id) && ids.has(id);
  const lines = ["flowchart TD"];
  for (const n of map.nodes)
    if (visible(n.id)) {
      lines.push(ids.get(n.id) + '["' + plain(n.label) + '"]');
      if (n.parent && visible(n.parent))
        lines.push(
          ids.get(n.parent) +
            " --> " +
            (n.relation ? "|" + plain(n.relation) + "| " : "") +
            ids.get(n.id),
        );
    }
  for (const e of map.cross_links)
    if (visible(e.origin) && visible(e.target))
      lines.push(
        ids.get(e.origin) +
          " -.-> |" +
          plain(e.label) +
          "| " +
          ids.get(e.target),
      );
  return lines.join("\n");
}
// Rebuild the drawing from inert geometry. Stylesheets, foreignObject, href and event attributes are excluded.
function geometry(raw: string, map: MapData) {
  const src = new DOMParser().parseFromString(
    raw,
    "image/svg+xml",
  ).documentElement;
  if (src.localName !== "svg") throw Error("Diagram unavailable.");
  const allowed = new Set(
    "svg g defs marker path rect circle ellipse line polygon polyline text tspan title desc".split(
      " ",
    ),
  );
  const attrs = new Set(
    "viewBox id class transform d x y x1 y1 x2 y2 dx dy width height rx ry cx cy r points markerWidth markerHeight orient refX refY text-anchor dominant-baseline".split(
      " ",
    ),
  );
  function copy(el: Element): Element | null {
    if (!allowed.has(el.localName)) return null;
    const out = document.createElementNS(
      "http://www.w3.org/2000/svg",
      el.localName,
    );
    for (const a of el.attributes)
      if (attrs.has(a.name)) out.setAttribute(a.name, a.value);
    const key =
      el.getAttribute("data-id") || el.id.match(/(?:flowchart-)(N\d+)-/)?.[1];
    if (key && /^N\d+$/.test(key) && map.nodes[Number(key.slice(1))])
      out.setAttribute("data-topic", map.nodes[Number(key.slice(1))].id);
    if (["path", "line", "polyline"].includes(el.localName)) {
      out.setAttribute("stroke", "#506d86");
      out.setAttribute("fill", "none");
    }
    if (["rect", "ellipse", "circle", "polygon"].includes(el.localName)) {
      out.setAttribute("fill", "#edf4f9");
      out.setAttribute("stroke", "#668099");
    }
    if (el.localName === "text") {
      out.setAttribute("fill", "#162d44");
      out.setAttribute("font-family", "Arial, sans-serif");
      out.setAttribute("font-size", "16");
    }
    for (const a of ["marker-end", "marker-start"]) {
      const v = el.getAttribute(a);
      if (v && /^url\(#[\w-]+\)$/.test(v)) out.setAttribute(a, v);
    }
    for (const child of el.childNodes) {
      if (child.nodeType === Node.TEXT_NODE)
        out.append(document.createTextNode(child.textContent || ""));
      else if (child instanceof Element) {
        const safe = copy(child);
        if (safe) out.append(safe);
      }
    }
    return out;
  }
  return copy(src) as SVGSVGElement;
}
export function MindDiagram({
  map,
  onChange,
}: {
  map: MapData;
  onChange: (m: MapData) => void;
}) {
  const [selected, select] = useState(map.nodes[0]?.id),
    [collapsed, collapse] = useState<string[]>([]),
    [zoom, setZoom] = useState(1),
    [error, fail] = useState(""),
    [label, setLabel] = useState("");
  const frame = useRef<HTMLDivElement>(null),
    panel = useRef<HTMLElement>(null),
    drawing = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number; l: number; t: number } | null>(
    null,
  );
  const current = map.nodes.find((n) => n.id === selected) || map.nodes[0];
  useEffect(() => setLabel(current.label), [current]);
  useEffect(() => {
    let active = true;
    const host = drawing.current;
    if (!host) return;
    const hidden = new Set<string>();
    function visit(id: string) {
      for (const n of map.nodes.filter((n) => n.parent === id)) {
        hidden.add(n.id);
        visit(n.id);
      }
    }
    collapsed.forEach(visit);
    host.replaceChildren();
    fail("");
    (async () => {
      const { default: mermaid } = await import("mermaid");
      mermaid.initialize({
        startOnLoad: false,
        securityLevel: "strict",
        htmlLabels: false,
        flowchart: { htmlLabels: false },
        theme: "neutral",
      });
      const result = await mermaid.render(
        "mi" + crypto.randomUUID().replaceAll("-", ""),
        syntax(map, hidden),
      );
      if (!active) return;
      const svg = geometry(result.svg, map);
      svg.setAttribute("aria-label", map.topic);
      svg.setAttribute("role", "img");
      svg.addEventListener("click", (e) => {
        const id = (e.target as Element)
          .closest("[data-topic]")
          ?.getAttribute("data-topic");
        if (id) select(id);
      });
      host.replaceChildren(svg);
    })().catch(() => {
      if (active) fail("Diagram unavailable. Use the topic outline below.");
    });
    return () => {
      active = false;
    };
  }, [map, collapsed]);
  async function download(png = false) {
    const svg = drawing.current?.querySelector("svg")?.cloneNode(true) as
      | SVGSVGElement
      | undefined;
    if (!svg) return;
    const box = svg.viewBox.baseVal;
    const factor = Math.min(2, 3000 / Math.max(box.width, box.height, 1));
    svg.setAttribute("width", String(Math.ceil(box.width * factor)));
    svg.setAttribute("height", String(Math.ceil(box.height * factor)));
    const src = URL.createObjectURL(
      new Blob([new XMLSerializer().serializeToString(svg)], {
        type: "image/svg+xml;charset=utf-8",
      }),
    );
    let href = src;
    try {
      if (png) {
        const img = new Image();
        img.src = src;
        await img.decode();
        const canvas = document.createElement("canvas");
        canvas.width = img.width;
        canvas.height = img.height;
        const ctx = canvas.getContext("2d");
        if (!ctx) throw Error();
        ctx.fillStyle = "white";
        ctx.fillRect(0, 0, img.width, img.height);
        ctx.drawImage(img, 0, 0);
        const blob = await new Promise<Blob | null>((ok) =>
          canvas.toBlob(ok, "image/png"),
        );
        if (!blob) throw Error();
        href = URL.createObjectURL(blob);
      }
      const link = document.createElement("a");
      link.href = href;
      link.download = "meetintel-map-" + map.id + (png ? ".png" : ".svg");
      link.click();
    } catch {
      fail("This browser could not export the drawing.");
    } finally {
      setTimeout(() => {
        URL.revokeObjectURL(src);
        if (href !== src) URL.revokeObjectURL(href);
      }, 1000);
    }
  }
  function outline(parent: string | null): React.ReactNode {
    return (
      <ul>
        {map.nodes
          .filter((n) => n.parent === parent)
          .map((n) => (
            <li key={n.id}>
              <button
                aria-pressed={current.id === n.id}
                onClick={() => select(n.id)}
              >
                {n.label}
              </button>
              {map.nodes.some((v) => v.parent === n.id) && (
                <>
                  <button
                    aria-label={"Toggle " + n.label}
                    aria-expanded={!collapsed.includes(n.id)}
                    onClick={() =>
                      collapse((old) =>
                        old.includes(n.id)
                          ? old.filter((i) => i !== n.id)
                          : [...old, n.id],
                      )
                    }
                  >
                    {collapsed.includes(n.id) ? "+" : "−"}
                  </button>
                  {!collapsed.includes(n.id) && outline(n.id)}
                </>
              )}
            </li>
          ))}
      </ul>
    );
  }
  return (
    <section ref={panel} className="panel media-form mind-panel">
      <h2>{map.topic}</h2>
      <p>
        {map.provider} · {map.model} · {map.passages_considered} of{" "}
        {map.total_passages ?? map.passages_considered} source passages{" "}
        {map.outdated && " · Outdated"}
      </p>
      {map.fallback_reason && <p className="notice">{map.fallback_reason}</p>}
      <div className="actions">
        <button onClick={() => setZoom((z) => Math.min(3, z + 0.25))}>
          Zoom in
        </button>
        <button onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}>
          Zoom out
        </button>
        <button
          onClick={() =>
            panel.current
              ?.requestFullscreen()
              .catch(() => fail("Fullscreen unavailable."))
          }
        >
          Fullscreen
        </button>
        <button onClick={() => download()}>Download SVG</button>
        <button onClick={() => download(true)}>Download PNG</button>
      </div>
      {error && <p role="status">{error}</p>}
      <div
        className="mind-viewport"
        ref={frame}
        onPointerDown={(e) => {
          if (frame.current)
            drag.current = {
              x: e.clientX,
              y: e.clientY,
              l: frame.current.scrollLeft,
              t: frame.current.scrollTop,
            };
        }}
        onPointerMove={(e) => {
          if (drag.current && e.buttons && frame.current) {
            frame.current.scrollLeft =
              drag.current.l + drag.current.x - e.clientX;
            frame.current.scrollTop =
              drag.current.t + drag.current.y - e.clientY;
          }
        }}
        onPointerUp={() => (drag.current = null)}
      >
        <div
          ref={drawing}
          style={{ width: zoom * 100 + "%" }}
          className="mind-drawing"
        />
      </div>
      <div className="live-fields">
        <div>
          <h3>Topic outline</h3>
          {outline(null)}
        </div>
        <div>
          <h3>{current.label}</h3>
          <p>{current.description}</p>
          {map.citations
            .filter((h) => current.cites.includes(h.id))
            .map((h) => (
              <p key={h.id}>
                <Citation h={h} />
              </p>
            ))}
          <label>
            Topic label
            <input
              value={label}
              maxLength={70}
              onChange={(e) => setLabel(e.target.value)}
            />
          </label>
          <button
            disabled={!label.trim() || label === current.label}
            onClick={() =>
              request<MapData>("/knowledge/maps/" + map.id, "PATCH", {
                node: current.id,
                previous: current.label,
                label,
              })
                .then(onChange)
                .catch((e) => fail(e.message))
            }
          >
            Save label
          </button>
        </div>
      </div>
    </section>
  );
}
