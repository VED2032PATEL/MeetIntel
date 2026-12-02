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
    .poll(() =>
      page.locator("audio").evaluate((a) => (a as HTMLAudioElement).duration),
    )
    .toBeGreaterThan(0.3);
});

test("a disconnected microphone releases its track and keeps the last container fragment", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const original = navigator.mediaDevices.getUserMedia.bind(
      navigator.mediaDevices,
    );
    navigator.mediaDevices.getUserMedia = async (constraints) => {
      const stream = await original(constraints);
      window.addEventListener(
        "disconnect-test-microphone",
        () => {
          const track = stream.getAudioTracks()[0];
          track.stop();
          track.dispatchEvent(new Event("ended"));
        },
        { once: true },
      );
      return stream;
    };
  });
  await page.goto("/live");
  await page.getByRole("button", { name: "Start recording" }).click();
  await expect(page.getByRole("timer")).toContainText("0:01");
  await page.evaluate(() =>
    window.dispatchEvent(new Event("disconnect-test-microphone")),
  );
  await expect(
    page.getByRole("heading", { name: "Local preview" }),
  ).toBeVisible({ timeout: 10000 });
  await page
    .getByRole("button", { name: "Save recording", exact: true })
    .click();
  await expect(page.getByRole("heading", { name: "Playback" })).toBeVisible();
});

test("denied microphone permission leaves recording controls usable", async ({
  page,
}) => {
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      throw new DOMException("Microphone permission denied", "NotAllowedError");
    };
  });
  await page.goto("/live");
  await page.getByRole("button", { name: "Start recording" }).click();
  await expect(page.getByRole("alert")).toContainText("permission denied");
  await expect(
    page.getByRole("button", { name: "Start recording" }),
  ).toBeEnabled();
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
