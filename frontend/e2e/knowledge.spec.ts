import { test, expect } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { syntax, type MapData } from "../src/components/MindDiagram";
import { resolve } from "node:path";

test("bundled Mermaid parses Hindi labels, tree relationships and separate cross-links", async ({
  page,
}) => {
  const graph = {
    nodes: [
      { id: "main", label: "प्रकाश", parent: null, relation: "" },
      {
        id: "plant",
        label: 'Leaf "quoted" %%{x}%%',
        parent: "main",
        relation: "उदाहरण",
      },
      { id: "light", label: "Light", parent: "main", relation: "contains" },
    ],
    cross_links: [{ origin: "plant", target: "light", label: "absorbs" }],
  } as MapData;
  await page.goto("about:blank");
  await page.addScriptTag({
    path: resolve("node_modules/mermaid/dist/mermaid.js"),
  });
  const result = await page.evaluate(
    async (source) => {
      const mermaid = (
        window as unknown as {
          mermaid: {
            initialize: (opts: object) => void;
            render: (id: string, source: string) => Promise<{ svg: string }>;
          };
        }
      ).mermaid;
      mermaid.initialize({
        startOnLoad: false,
        htmlLabels: false,
        securityLevel: "strict",
      });
      return (await mermaid.render("verified", source)).svg;
    },
    syntax(graph, new Set()),
  );
  expect(result).toContain("उदाहरण");
  expect(result).toContain("absorbs");
});

test("search, saved answers and exported diagrams open the selected document page", async ({
  page,
}) => {
  test.setTimeout(90000);
  const title = "p5-photosynthesis.txt";
  await page.goto("/documents");
  await page.locator("input[type=file]").setInputFiles({
    name: title,
    mimeType: "text/plain",
    buffer: Buffer.from("Chlorophyll absorbs sunlight during photosynthesis."),
  });
  await page.getByRole("button", { name: "Import documents" }).click();
  await expect(page.locator("article").filter({hasText: title})).toContainText(/Revision 1 · completed/);
  await page.goto("/search");
  const source = page.getByLabel("Documents", { exact: true });
  await source.selectOption({ label: title });
  await page.getByLabel("Retrieval mode").selectOption("keyword");
  await page.getByLabel("Search materials").fill("chlorophyll");
  await page.getByRole("button", { name: "Search library" }).click();
  const citation = page.getByRole("link", {
    name: new RegExp(title + " · page 1"),
  });
  await expect(citation).toBeVisible();
  await page.getByRole("button", { name: "Assistant", exact: true }).click();
  await page
    .getByLabel("Question", { exact: true })
    .fill("What absorbs sunlight?");
  await page.getByRole("button", { name: "Ask assistant" }).click();
  await expect(
    page.getByText("Retrieved evidence", { exact: true }),
  ).toBeVisible({ timeout: 15000 });
  await page.reload();
  await page
    .getByLabel("Conversation")
    .selectOption({ label: "What absorbs sunlight?" });
  await page.getByText("Evidence 1", { exact: true }).click();
  await expect(citation).toBeVisible();
  await page.getByRole("button", { name: "Mind Maps", exact: true }).click();
  await page.getByRole("button", { name: "Generate mind map" }).click();
  const drawing = page.locator(".mind-drawing svg");
  await expect(drawing.locator("text").first()).toBeVisible({ timeout: 30000 });
  await drawing.locator('[data-topic="n0"]').first().click();
  await expect(page.getByLabel("Topic label")).toHaveValue(/Chlorophyll/);
  await page.getByRole("button", { name: "Zoom in" }).click();
  const save = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download SVG" }).click();
  const download = await save;
  const exported = await readFile((await download.path())!, "utf8");
  expect(exported).toContain("Chlorophyll");
  expect(exported).not.toMatch(/<foreignObject|<script|<image|<a\s/i);
  const png = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download PNG" }).click();
  expect(
    (await readFile((await (await png).path())!)).subarray(1, 4).toString(),
  ).toBe("PNG");
  await page.getByLabel("Topic label").fill("Photosynthesis notes");
  await page.getByRole("button", { name: "Save label" }).click();
  await expect(
    page.getByRole("button", { name: "Photosynthesis notes", exact: true }),
  ).toBeVisible();
  await citation.click();
  await expect(page).toHaveURL(/documents\?d=\d+&r=\d+&p=1/);
  await expect(
    page
      .getByText("Chlorophyll absorbs sunlight during photosynthesis.", {
        exact: true,
      })
      .first(),
  ).toBeVisible();
  page.once("dialog", (d) => d.accept());
  await page
    .getByRole("button", { name: "Delete", exact: true })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "No documents yet" }),
  ).toBeVisible();
});
