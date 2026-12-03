import { describe, expect, it } from "vitest";
import { syntax, type MapData } from "./MindDiagram";

describe("mind map diagram template", () => {
  it("renders only application node identifiers and plain multilingual labels", () => {
    const map = {
      nodes: [
        { id: "private", label: 'कोशिका "click" %%{init}%%', parent: null },
        {
          id: "other",
          label: "A <b>cell</b>",
          parent: "private",
          relation: "contains",
        },
      ],
      cross_links: [{ origin: "other", target: "private", label: "relates" }],
    } as MapData;
    const diagram = syntax(map, new Set());
    expect(diagram).toContain("कोशिका");
    expect(diagram).toContain("N0 --> |contains| N1");
    expect(diagram).not.toMatch(/%%|[<>]b|private|other|[{}]/);
    expect(syntax(map, new Set(["other"]))).not.toContain("N1");
  });
});
