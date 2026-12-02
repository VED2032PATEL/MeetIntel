import { expect, test } from "@playwright/test";
import { resolve } from "node:path";

const real = process.env.MEETINTEL_REAL_ASR === "1";
test.use({
  permissions: ["microphone"],
  launchOptions: {
    args: [
      "--use-fake-device-for-media-stream",
      "--use-fake-ui-for-media-stream",
      ...(real
        ? [
            "--use-file-for-fake-audio-capture=" +
              resolve("../.local/live-test.wav"),
          ]
        : []),
    ],
  },
});

test("capture survives a caption outage, pause, resume and reload", async ({
  page,
}) => {
  await page.route("**/api/live", (route) => route.abort());
  await page.goto("/live");
  await page.getByRole("button", { name: "Start recording" }).click();
  await expect(page.getByText("Saving audio in this browser")).toBeVisible();
  await expect(page.getByRole("alert")).toContainText("Captions unavailable");
  await expect(page.getByRole("timer")).toContainText("0:01");
  await page.getByRole("button", { name: "Pause", exact: true }).click();
  await expect(page.getByText("Recording paused")).toBeVisible();
  await page.getByRole("button", { name: "Resume", exact: true }).click();
  await expect(page.getByRole("timer")).toContainText("0:02");
  await page.reload();
  await page.getByRole("button", { name: /^Open / }).click();
  await expect(
    page.getByRole("heading", { name: "Local preview" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Save recording", exact: true })
    .click();
  await expect(page.getByRole("heading", { name: "Playback" })).toBeVisible();
  await expect
    .poll(() => page.locator("audio").evaluate((a) => (a as HTMLAudioElement).duration))
    .toBeGreaterThan(0.3);
});

test("real tiny model captions a captured public speech on CPU", async ({
  page,
}) => {
  test.skip(!real, "Requires the cached public speech and tiny model.");
  test.setTimeout(90000);
  await page.goto("/live");
  await page.getByRole("button", { name: "Start recording" }).click();
  await expect(page.getByText(/Faster Whisper · tiny/)).toBeVisible({
    timeout: 30000,
  });
  await expect(page.getByText(/country|fellow|americans/i).first()).toBeVisible(
    { timeout: 40000 },
  );
  await page.getByRole("button", { name: "Stop recording" }).click();
  await expect(
    page.getByRole("heading", { name: "Local preview" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Save recording", exact: true })
    .click();
  await expect(page.getByRole("heading", { name: "Playback" })).toBeVisible();
});
