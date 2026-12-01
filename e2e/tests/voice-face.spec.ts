/**
 * Voice and face check-ins (design §4.6) with Chromium's fake microphone and camera.
 * Both are off by default; the first tap explains the feature and records consent, and only then
 * does the browser open the device.
 */
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test } from "@playwright/test";

import { openChat, signUpAnonymous } from "./helpers";

const fixtures = resolve(dirname(fileURLToPath(import.meta.url)), "../fixtures");

// A fake microphone that plays a spoken sentence once, and a fake camera showing a smiling face.
test.use({
  launchOptions: {
    args: [
      "--use-fake-ui-for-media-stream",
      "--use-fake-device-for-media-stream",
      `--use-file-for-fake-audio-capture=${fixtures}/voice_tired.wav%noloop`,
      `--use-file-for-fake-video-capture=${fixtures}/face_smiling.mjpeg`,
    ],
  },
});

test("voice: consent, record, transcript in the box, sent like typing", async ({ page }) => {
  await signUpAnonymous(page);
  await openChat(page);
  await page.getByTestId("voice-button").click();
  await expect(page.getByTestId("consent-dialog")).toBeVisible();
  await page.getByTestId("consent-accept").click();
  await expect(page.getByTestId("voice-timer")).toBeVisible();
  await page.waitForTimeout(3500);
  await page.getByTestId("voice-button").click();

  await expect(page.getByTestId("chat-input")).toHaveValue(/assignments are piling up/i, { timeout: 20_000 });
  // No tone-of-voice model ships (ml/reports/voice_tone_report.md), so only the words are added.
  await expect(page.getByTestId("reading-voice")).toHaveCount(0);
  await page.getByTestId("chat-send").click();
  await expect(page.getByTestId("msg-user").last()).toContainText(/assignments are piling up/i);
  await expect(page.getByTestId("emotion-chip").last()).toBeVisible();

  const me = await (await page.request.get("/api/me")).json();
  expect(me.settings.voice_enabled).toBe(true);
  expect(me.consents.some((c: { purposes: string[]; withdrawn_at: string | null }) => c.purposes.includes("voice") && !c.withdrawn_at)).toBe(true);
});

test("face: a smile is read on the device, the camera closes, and the reading is not used", async ({ page }) => {
  await signUpAnonymous(page);
  await openChat(page);
  await page.getByTestId("face-button").click();
  await page.getByTestId("consent-accept").click();
  await expect(page.getByTestId("face-result")).toContainText("happy", { timeout: 30_000 });
  // The camera is released as soon as the reading is done.
  expect(await page.evaluate(() => (document.querySelector("[data-testid=face-dialog] video") as HTMLVideoElement | null)?.srcObject ?? null)).toBeNull();
  // Raise-only: a face that looks fine never counts (people smile at cameras).
  await expect(page.getByTestId("face-not-used")).toBeVisible();
  await expect(page.getByTestId("face-use")).toHaveCount(0);
  await page.getByTestId("face-discard").click();
  await expect(page.getByTestId("reading-face")).toHaveCount(0);
});

test("Settings: switching on asks first, switching off withdraws consent", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("nav-settings").click();
  const face = page.getByTestId("face-toggle");
  await expect(face).not.toBeChecked();
  await face.click();
  await page.getByTestId("consent-cancel").click();
  await expect(face).not.toBeChecked();
  await face.click();
  await page.getByTestId("consent-accept").click();
  await expect(face).toBeChecked();
  await face.click();
  await expect(face).not.toBeChecked();
  const me = await (await page.request.get("/api/me")).json();
  const faceConsents = me.consents.filter((c: { purposes: string[] }) => c.purposes.includes("face"));
  expect(faceConsents.length).toBe(1);
  expect(faceConsents[0].withdrawn_at).not.toBeNull();
});
