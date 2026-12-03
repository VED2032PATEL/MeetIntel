import { expect, test } from "@playwright/test";
import { resolve } from "node:path";

test("local speech upload, transcript persistence and timestamp seeking", async ({
  page,
}) => {
  test.skip(
    process.env.MEETINTEL_REAL_ASR !== "1",
    "Requires the explicit local base model and public test fixture.",
  );
  test.setTimeout(150000);
  await page.goto("/upload");
  await page
    .getByLabel("Recording file")
    .setInputFiles(resolve("../.local/jfk.flac"));
  await page.getByLabel("Recording title").fill("Public speech playback test");
  await page.getByRole("button", { name: "Upload and transcribe" }).click();
  await page.getByRole("link", { name: "Open recording" }).click();
  await expect(page.getByText("faster-whisper", { exact: true })).toBeVisible({
    timeout: 100000,
  });
  await page.reload();
  const button = page.getByRole("button", { name: /Seek to / }).last();
  await expect(button).toBeVisible();
  const response = await page.request.get(
    "/api" + new URL(page.url()).pathname + "/transcript",
  );
  const tr = await response.json();
  const last = tr.segments.at(-1).start_ms / 1000;
  await button.click();
  await expect
    .poll(() =>
      page
        .locator("audio")
        .evaluate((el) => (el as HTMLAudioElement).currentTime),
    )
    .toBeCloseTo(last, 2);
  await expect(page.getByText(/ask/i).last()).toBeVisible();
  await page.getByRole("button", { name: "Edit transcript" }).click();
  await page.getByLabel("Segment text").first().fill("Reviewed नमस्ते");
  await page.getByRole("button", { name: "Save revision" }).click();
  await expect(
    page.getByRole("heading", { name: "Transcript · revision 2" }),
  ).toBeVisible();
  await page.getByLabel("Find in transcript").fill("नमस्ते");
  await expect(page.locator("mark")).toHaveText("नमस्ते");
  await page.getByLabel("Revision history").selectOption("1");
  await expect(page.locator("mark")).toHaveCount(0);
  await page.goto("/search");
  await page.getByLabel("Retrieval mode").selectOption("keyword");
  await page.getByLabel("Source type").selectOption("transcript");
  await page.getByLabel("Search materials").fill("नमस्ते");
  await page.getByRole("button", { name: "Search library" }).click();
  await page
    .getByRole("link", { name: /Public speech playback test ·/ })
    .click();
  await expect(page).toHaveURL(/ms=\d+&rev=2/);
  const seek = Number(new URL(page.url()).searchParams.get("ms")) / 1000;
  await expect
    .poll(() =>
      page
        .locator("audio")
        .evaluate((el) => (el as HTMLAudioElement).currentTime),
    )
    .toBeCloseTo(seek, 2);
  await page.goto("/recordings");
  await page.getByLabel("Find a recording").fill("Public speech playback test");
  await page.getByRole("button", { name: "Organize" }).click();
  await page.getByLabel("Folder", { exact: true }).last().fill("Lectures");
  await page.getByLabel("Tags (comma separated)").fill("history, speech");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText(/Lectures · history · speech/)).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Find a recording")).toHaveValue(
    "Public speech playback test",
  );
  await expect(page.getByText(/Lectures · history · speech/)).toBeVisible();
});
