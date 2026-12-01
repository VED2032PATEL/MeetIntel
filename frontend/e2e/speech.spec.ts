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
});
