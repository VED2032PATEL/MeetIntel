import { expect, test } from "@playwright/test";

test("the dashboard queues a real check and persists it across reload", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Backend connected")).toBeVisible();
  await page.getByRole("button", { name: "Run database check" }).click();
  await expect(page.getByText(/100% · completed/).first()).toBeVisible();
  await page.reload();
  await expect(page.getByText(/100% · completed/).first()).toBeVisible();
  await page.getByRole("link", { name: "Privacy settings" }).click();
  await expect(page.getByRole("heading", { name: "Runtime diagnostics" })).toBeVisible();
  await expect(page.getByRole("checkbox", { name: /Live microphone audio/ })).toBeDisabled();
});

test("navigation works on a narrow viewport and planned routes describe availability", async ({ page }) => {
  await page.setViewportSize({width: 390, height: 844});
  await page.goto("/documents");
  await expect(page.getByRole("heading", {name: "No documents yet"})).toBeVisible();
  await page.getByRole("button", {name:"Open navigation"}).click();
  await page.getByRole("link", {name:"Live Recording", exact:true}).click();
  await expect(page.getByText("Planned for a later development phase.")).toBeVisible();
  expect(await page.evaluate(() => document.body.scrollWidth <= window.innerWidth)).toBe(true);
});

test("connection failure is visible without fabricated library counts", async ({ page }) => {
  await page.route("**/api/health", route => route.abort());
  await page.goto("/");
  await expect(page.getByRole("heading", {name:"Backend unavailable"})).toBeVisible();
  await expect(page.getByRole("button", {name:"Run database check"})).toHaveCount(0);
});
