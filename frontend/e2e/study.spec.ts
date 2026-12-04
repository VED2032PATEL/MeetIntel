import { test, expect } from "@playwright/test";

test("document-only generation persists and citations open the source page", async ({
  page,
}) => {
  await page.goto("/documents");
  await page
    .locator("input[type=file]")
    .setInputFiles({
      name: "p4-public.md",
      mimeType: "text/markdown",
      buffer: Buffer.from(
        "# Angular momentum\nAn isolated system conserves angular momentum.",
      ),
    });
  await page.getByRole("button", { name: "Import documents" }).click();
  await expect(page.locator("article").filter({hasText: "p4-public.md"})).toContainText(/Revision 1 · completed/);
  await page.goto("/study-tools");
  await page.getByLabel(/p4-public.md/).check();
  await page.getByRole("button", { name: "Generate study material" }).click();
  await expect(
    page.getByText(/Extractive output in the source language/),
  ).toBeVisible();
  await page
    .getByRole("link", { name: /Document \d+ · p1/ })
    .first()
    .click();
  await expect(
    page
      .getByRole("heading", { name: "Angular momentum", exact: false })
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
