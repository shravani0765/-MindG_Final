/** Face check-in with a fake camera showing a sad face (RAVDESS frame, see fixtures/README.md). */
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test } from "@playwright/test";

import { openChat, signUpAnonymous } from "./helpers";

const fixtures = resolve(dirname(fileURLToPath(import.meta.url)), "../fixtures");
test.use({
  launchOptions: {
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-video-capture=${fixtures}/face_sad.mjpeg`],
  },
});

test("face: a sad reading can be added, is fused with the words and stored with the message", async ({ page }) => {
  await signUpAnonymous(page);
  await openChat(page);
  await page.getByTestId("face-button").click();
  await page.getByTestId("consent-accept").click();
  await expect(page.getByTestId("face-result")).toContainText("sad", { timeout: 30_000 });
  await expect(page.getByTestId("face-not-used")).toHaveCount(0);
  await page.getByTestId("face-use").click();
  await expect(page.getByTestId("reading-face")).toContainText("looked sad");

  await page.getByTestId("chat-input").fill("Today was fine I guess");
  await page.getByTestId("chat-send").click();
  await expect(page.getByTestId("modality-breakdown").last()).toContainText("Face: Sad");
  await expect(page.getByTestId("reading-face")).toHaveCount(0); // cleared after sending
  const msgs = (await (await page.request.get("/api/chat/history")).json()).messages;
  expect(msgs.find((m: { role: string }) => m.role === "user").modalities.face.label).toBe("sad");
});

test("Home check-in: a removed face reading is not sent", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("face-button").click();
  await page.getByTestId("consent-accept").click();
  await page.getByTestId("face-use").click({ timeout: 30_000 });
  await page.getByTestId("reading-face-remove").click();
  await expect(page.getByTestId("reading-face")).toHaveCount(0);
  await page.getByTestId("home-checkin-input").fill("Just a normal day");
  await page.getByTestId("home-checkin-send").click();
  await expect(page.getByTestId("home-reply")).toBeVisible(); // a normal reply stays on Home
  const msgs = (await (await page.request.get("/api/chat/history")).json()).messages;
  expect(msgs.find((m: { role: string }) => m.role === "user").modalities).toBeNull();
});
