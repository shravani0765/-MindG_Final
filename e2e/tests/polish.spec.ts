/**
 * Roadmap V4 polish: the QuickTime fallback for videos (older iPhones), how strong a check-in feels
 * (1-5) choosing a lighter or deeper sound, a sound per mood, and the default volume and timer.
 */
import { expect, test, type Page } from "@playwright/test";

import { signUpAnonymous } from "./helpers";

test.use({ launchOptions: { args: ["--autoplay-policy=no-user-gesture-required"] } });

type Audio = { playing: boolean; presetId: string | null; master: number; timerEndsAt: number | null };
const audio = (page: Page): Promise<Audio> =>
  page.evaluate(() => (window as unknown as { __mgAudio: { state: () => Audio } }).__mgAudio.state());

/**
 * Pretend to be a browser that can't decode WebM (Safari on iOS 14 and older), or nothing at all.
 * Chromium's own source selection still rejects video/quicktime and fires `error` on that <source>;
 * a Safari wouldn't, so with `mov` that error is swallowed before React sees it.
 */
const stubVideo = (page: Page, mov: boolean) =>
  page.addInitScript((canMov) => {
    HTMLMediaElement.prototype.canPlayType = function (type: string) {
      if (type.startsWith("video/webm")) return "";
      return canMov && (type.startsWith("video/quicktime") || type.startsWith("video/mp4")) ? "maybe" : "";
    };
    if (canMov) {
      window.addEventListener(
        "error",
        (e) => {
          if (e.target instanceof HTMLSourceElement && e.target.type === "video/quicktime") e.stopImmediatePropagation();
        },
        true,
      );
    }
  }, mov);

test("without WebM, videos offer Wikimedia's QuickTime copy", async ({ page }) => {
  await stubVideo(page, true);
  await signUpAnonymous(page);
  await page.goto("/library");
  const player = page.getByTestId("video-player").first();
  await expect(player).toBeVisible();
  await expect(player.locator('source[type="video/webm"]')).toHaveCount(0);
  await expect(player.getByTestId("video-source-mov")).toHaveAttribute("src", /^https:\/\/upload\.wikimedia\.org\/.+\.360p\.mpeg4\.mov$/);
});

test("a device that can play neither gets the note and the source link", async ({ page }) => {
  await stubVideo(page, false);
  await signUpAnonymous(page);
  await page.goto("/library");
  await expect(page.getByText("This video can't play on this device.").first()).toBeVisible();
  await expect(page.getByTestId("video-player")).toHaveCount(0);
});

test("how strong it feels picks a lighter or deeper sound, and the Journal shows it", async ({ page }) => {
  await signUpAnonymous(page);
  // A heavy feeling at 1/5 gets the light ambience instead of the mood's usual sound.
  await page.getByTestId("home-checkin-input").fill("Assignments are piling up and I'm really stressed about it.");
  await page.getByTestId("intensity-1").click();
  await expect(page.getByTestId("intensity-1")).toHaveAttribute("aria-checked", "true");
  await page.getByTestId("home-checkin-send").click();
  await expect(page.getByTestId("mood-sound-label")).toHaveText("Forest wind");
  // The choice resets after sending.
  await expect(page.getByTestId("intensity-1")).toHaveAttribute("aria-checked", "false");

  // At 5/5 in Chat it gets the grounding preset.
  await page.getByTestId("nav-chat").click();
  await page.getByTestId("chat-input").fill("Everything is too much today, I'm overwhelmed and stressed.");
  await page.getByTestId("intensity-5").click();
  await page.getByTestId("chat-send").click();
  await expect(page.getByTestId("mood-sound-label").last()).toHaveText("Brown noise + 432 Hz");

  await page.getByTestId("nav-journal").click();
  await expect(page.getByText("strength 1/5")).toBeVisible();
  await expect(page.getByText("strength 5/5")).toBeVisible();
});

test("a sound chosen for a mood replaces the suggestion, even at 5/5", async ({ page }) => {
  await signUpAnonymous(page);
  await page.goto("/settings");
  for (const mood of ["sad", "angry", "anxious", "stressed", "happy", "normal"]) {
    await page.getByTestId(`mood-sound-${mood}`).selectOption("night-ambience");
    await expect(page.getByTestId(`mood-sound-${mood}`)).toHaveValue("night-ambience");
  }
  await page.reload();
  await expect(page.getByTestId("mood-sound-sad")).toHaveValue("night-ambience");

  await page.getByTestId("nav-home").click();
  await page.getByTestId("home-checkin-input").fill("Assignments are piling up and I'm really stressed about it.");
  await page.getByTestId("intensity-5").click();
  await page.getByTestId("home-checkin-send").click();
  await expect(page.getByTestId("mood-sound-label")).toHaveText("Night ambience");

  // Back to the suggestion.
  await page.goto("/settings");
  await page.getByTestId("mood-sound-stressed").selectOption("");
  await expect(page.getByTestId("mood-sound-stressed")).toHaveValue("");
});

test("the default volume and sleep timer follow the account", async ({ page }) => {
  await signUpAnonymous(page);
  await page.goto("/settings");
  await page.getByTestId("sound-timer").selectOption("5");
  await expect(page.getByTestId("sound-timer")).toHaveValue("5");
  await page.getByTestId("sound-volume").fill("0.3");
  await expect(page.getByTestId("sound-volume-value")).toHaveText("30%");
  await expect.poll(async () => (await audio(page)).master).toBeCloseTo(0.3);
  // The slider saves itself after it stops moving; a reload must bring it back.
  await expect
    .poll(async () => (await (await page.request.get("/api/me")).json()).settings.sound_volume)
    .toBeCloseTo(0.3);
  await page.reload();
  await expect(page.getByTestId("sound-volume-value")).toHaveText("30%");
  await expect.poll(async () => (await audio(page)).master).toBeCloseTo(0.3);

  // A sound started anywhere gets the 5-minute timer.
  await page.getByTestId("nav-home").click();
  await page.getByTestId("quick-calm-121").click();
  await expect.poll(async () => (await audio(page)).playing).toBe(true);
  const st = await audio(page);
  expect(st.timerEndsAt).not.toBeNull();
  const minutes = (st.timerEndsAt! - Date.now()) / 60_000;
  expect(minutes).toBeGreaterThan(4.5);
  expect(minutes).toBeLessThanOrEqual(5);
});

const settings = async (page: Page) => (await (await page.request.get("/api/me")).json()).settings;

test("quick changes to two moods are both kept, and the choice shows at once", async ({ page }) => {
  await signUpAnonymous(page);
  // Slow saves, so the second choice is made while the first is still on its way.
  await page.route("**/api/me/settings", async (route) => {
    await new Promise((r) => setTimeout(r, 600));
    await route.continue();
  });
  await page.goto("/settings");
  await page.getByTestId("mood-sound-sad").selectOption("night-ambience");
  await expect(page.getByTestId("mood-sound-sad")).toHaveValue("night-ambience"); // no snap back
  await page.getByTestId("mood-sound-angry").selectOption("pink-noise");
  await expect(page.getByTestId("mood-sound-sad")).toHaveValue("night-ambience");
  await expect.poll(async () => (await settings(page)).sound_moods, { timeout: 5000 }).toEqual({
    sad: "night-ambience",
    angry: "pink-noise",
  });
});

test("a volume moved just before leaving Settings is still saved", async ({ page }) => {
  await signUpAnonymous(page);
  await page.goto("/settings");
  await page.getByTestId("sound-volume").fill("0.2");
  await page.getByTestId("nav-home").click(); // within the 400 ms the slider waits
  await expect.poll(async () => (await settings(page)).sound_volume).toBeCloseTo(0.2);
});

test("No timer on the mini-player stays off when switching sounds", async ({ page }) => {
  await signUpAnonymous(page);
  await page.request.patch("/api/me/settings", { data: { sound_timer: 20 } });
  await page.goto("/library");
  await page.getByTestId("library-tab-sounds").click();
  await page.getByTestId("sound-card-pink-noise").getByTestId("sound-card-play").click();
  await expect.poll(async () => (await audio(page)).timerEndsAt).not.toBeNull();
  await page.getByTestId("mini-timer").selectOption("off");
  await expect.poll(async () => (await audio(page)).timerEndsAt).toBeNull();
  // Another sound in the same listening session: the 20-minute default doesn't come back.
  await page.getByTestId("sound-card-soft-bowl").getByTestId("sound-card-play").click();
  await expect.poll(async () => (await audio(page)).presetId).toBe("soft-bowl");
  expect((await audio(page)).timerEndsAt).toBeNull();
  // After stopping, a new session starts with the default again.
  await page.getByTestId("sound-card-soft-bowl").getByTestId("sound-card-stop").click();
  await page.getByTestId("sound-card-pink-noise").getByTestId("sound-card-play").click();
  await expect.poll(async () => (await audio(page)).timerEndsAt).not.toBeNull();
});

test("the strength picker is one tab stop with arrow keys", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("home-checkin-input").focus();
  await page.keyboard.press("Tab");
  await expect(page.getByTestId("intensity-1")).toBeFocused();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  await expect(page.getByTestId("intensity-3")).toBeFocused();
  await expect(page.getByTestId("intensity-3")).toHaveAttribute("aria-checked", "true");
  await page.keyboard.press("Tab");
  await expect(page.locator("[data-testid^=intensity-]:focus")).toHaveCount(0);
});
