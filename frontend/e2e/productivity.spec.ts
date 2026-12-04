import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

test("document to confirmed calendar event and scheduled Anki card", async ({
  page,
}) => {
  test.setTimeout(90000);
  const title = "phase-six-optics.txt";
  await page.goto("/documents");
  await page
    .locator("input[type=file]")
    .setInputFiles({
      name: title,
      mimeType: "text/plain",
      buffer: Buffer.from(
        "The optics assignment is due 2034-04-12. Refraction changes the direction of light.",
      ),
    });
  await page.getByRole("button", { name: "Import documents" }).click();
  await expect(page.getByText(/Revision 1 · completed/).first()).toBeVisible();
  const docs = (await (await page.request.get("/api/documents")).json()) as {
    id: number;
    title: string;
  }[];
  const doc = docs.find((d) => d.title === title)!;
  try {
    await page.goto("/documents?d=" + doc.id);
    await page.getByRole("button", { name: "Assistant", exact: true }).click();
    await expect(
      page.getByRole("button", { name: "Ask assistant" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Mind maps", exact: true }).click();
    await expect(
      page.getByRole("button", { name: "Generate mind map" }),
    ).toBeVisible();
    await page.goto("/tasks");
    await page
      .getByRole("button", { name: "Find grounded suggestions" })
      .click();
    const row = page
      .locator("article")
      .filter({ hasText: "The optics assignment is due" });
    await expect(row).toContainText("needs confirmation");
    await row.getByRole("button", { name: "Edit task" }).click();
    await page
      .getByLabel("I confirm the displayed date", { exact: false })
      .check();
    await page.getByRole("button", { name: "Save task" }).click();
    await expect(row).toContainText(" · confirmed");
    await row.getByRole("button", { name: "Accept", exact: true }).click();
    await page.getByRole("button", { name: "Upcoming", exact: true }).click();
    await row.getByRole("checkbox").check();
    const calendar = page.waitForEvent("download");
    await page.getByRole("button", { name: "Export ICS", exact: true }).click();
    expect(await readFile((await (await calendar).path())!, "utf8")).toContain(
      "DTSTART;VALUE=DATE:20340412",
    );
    await row.getByRole("button", { name: "Complete", exact: true }).click();
    await page.getByRole("button", { name: "Completed", exact: true }).click();
    await expect(row.getByRole("button", { name: "Reopen" })).toBeVisible();
    await page.goto("/study-tools/decks");
    await page.getByLabel("Deck name").fill("Optics");
    await page
      .getByRole("button", { name: "Create deck", exact: true })
      .click();
    await page.getByLabel("Find a source passage").fill("refraction");
    await page.getByRole("button", { name: "Find passage" }).click();
    await expect(page.getByText("1 matching passages.")).toBeVisible();
    await page
      .getByRole("combobox", { name: "Card source", exact: true })
      .selectOption({ index: 1 });
    await page
      .getByLabel("Question", { exact: true })
      .fill("What changes the direction of light?");
    await page.getByLabel("Answer", { exact: true }).fill("Refraction");
    await page.getByRole("button", { name: "Save card", exact: true }).click();
    await page.getByRole("button", { name: "Reveal card" }).click();
    await page.getByRole("button", { name: "Known", exact: true }).click();
    await expect(
      page.getByText("No cards due in this selection."),
    ).toBeVisible();
    const file = page.waitForEvent("download");
    await page.getByRole("button", { name: "Export APKG" }).click();
    expect(
      (await readFile((await (await file).path())!)).subarray(0, 2).toString(),
    ).toBe("PK");
    await page
      .getByRole("link", { name: /phase-six-optics.txt · page 1/ })
      .click();
    await expect(page).toHaveURL(
      new RegExp("documents\\?d=" + doc.id + "&r=.+&p=1"),
    );
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/tasks");
    await page.getByRole("button", { name: "Calendar", exact: true }).click();
    await expect(page.getByLabel("Calendar month")).toBeVisible();
    expect(
      await page.evaluate(() => document.body.scrollWidth <= window.innerWidth),
    ).toBe(true);
  } finally {
    await page.request.delete("/api/documents/" + doc.id, {
      headers: { "X-MeetIntel": "workspace" },
    });
  }
});

test("settings applies preferences across routes without a Gemini probe", async ({
  page,
}) => {
  let probes = 0;
  page.on("request", (r) => {
    if (r.url().includes("/providers/gemini/test")) probes++;
  });
  const original = await (
    await page.request.get("/api/product/preferences")
  ).json();
  try {
    await page.goto("/settings");
    await page.getByLabel("Study output language").selectOption("Hindi");
    await page.getByRole("button", { name: "Save preferences" }).click();
    await expect(page.getByText("Preferences saved.")).toBeVisible();
    await page.goto("/study-tools");
    await expect(page.getByLabel("Output language")).toHaveValue("Hindi");
    await page.goto("/analytics");
    await expect(
      page.getByRole("heading", { name: "Provider usage" }),
    ).toBeVisible();
    expect(probes).toBe(0);
  } finally {
    await page.request.put("/api/product/preferences", {
      headers: { "X-MeetIntel": "workspace" },
      data: original,
    });
  }
});
