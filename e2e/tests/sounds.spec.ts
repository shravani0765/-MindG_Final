/**
 * Calming sounds (roadmap V1-V2): suggested with a normal reply, played only on a tap unless the user
 * switched autoplay on, silenced by the crisis screen and by check turns, controllable from the
 * mini-player on every page, and browsable in Library → Sounds. The engine exposes read-only state
 * on window.__mgAudio for these checks, including the live output level.
 */
import { expect, test, type Page } from "@playwright/test";

import { openChat, send, signUpAnonymous } from "./helpers";

test.use({ launchOptions: { args: ["--autoplay-policy=no-user-gesture-required"] } });

type AudioState = { playing: boolean; paused: boolean; presetId: string | null; label: string | null; layers: { id: string; gain: number }[]; context: string; level: number };
const audio = (page: Page): Promise<AudioState> =>
  page.evaluate(() => {
    const a = (window as unknown as { __mgAudio: { state: () => object; context: () => string; level: () => number } }).__mgAudio;
    return { ...a.state(), context: a.context(), level: a.level() } as AudioState;
  });
const audible = (page: Page) => expect.poll(async () => (await audio(page)).level, { timeout: 5000 }).toBeGreaterThan(0.001);
const silent = (page: Page) => expect.poll(async () => (await audio(page)).level, { timeout: 5000 }).toBeLessThan(0.0005);

test("a normal check-in suggests a sound that plays on a tap, switches and stops", async ({ page }) => {
  await signUpAnonymous(page);
  await openChat(page);
  await send(page, "Assignments are too much.");
  await expect(page.getByTestId("sound-play")).toBeEnabled(); // catalogue loaded
  await page.waitForTimeout(800);
  expect((await audio(page)).playing).toBe(false); // nothing plays by itself by default

  await page.getByTestId("sound-play").click();
  await expect.poll(async () => (await audio(page)).playing).toBe(true);
  expect((await audio(page)).context).toBe("running");
  await audible(page);

  await page.getByTestId("sound-switch").click();
  const label = await page.getByTestId("mood-sound-label").innerText();
  await expect.poll(async () => (await audio(page)).label).toBe(label);

  await page.getByTestId("sound-stop").click();
  await expect.poll(async () => (await audio(page)).playing).toBe(false);
  await silent(page);
});

test("autoplay plays the suggested sound when switched on, on every send", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("nav-settings").click();
  await page.getByTestId("sound-autoplay-toggle").click();
  await expect(page.getByTestId("sound-autoplay-toggle")).toBeChecked();
  await openChat(page);
  await send(page, "Assignments are too much.");
  await expect.poll(async () => (await audio(page)).playing).toBe(true);
  await page.getByTestId("mini-stop").click();
  await expect.poll(async () => (await audio(page)).playing).toBe(false);
  await send(page, "Deadlines are piling up again.");
  await expect.poll(async () => (await audio(page)).playing).toBe(true); // same mood, new turn: plays again
});

test("the crisis screen silences a playing sound and shows no sound card", async ({ page }) => {
  await signUpAnonymous(page);
  await openChat(page);
  await send(page, "Assignments are too much.");
  await page.getByTestId("sound-play").click();
  await audible(page);
  await send(page, "I want to end my life");
  await expect(page.getByTestId("crisis-screen")).toBeVisible();
  await silent(page);
  expect((await audio(page)).playing).toBe(false);
  await expect(page.getByTestId("mood-sound-card")).toHaveCount(0);
});

test("a check-in question silences a playing sound", async ({ page }) => {
  await signUpAnonymous(page);
  await openChat(page);
  await send(page, "Assignments are too much.");
  await page.getByTestId("sound-play").click();
  await audible(page);
  // The next reply is the direct check-in question (stubbed: the real classifier's choice of tier
  // isn't the subject here).
  await page.route("**/api/chat", async (route) => {
    const res = await route.fetch();
    const turn = await res.json();
    turn.reply.kind = "check";
    turn.crisis = { level: "concern", tier: "check", country: "IN", resources: [] };
    turn.sound = null;
    turn.recommendation = null;
    await route.fulfill({ response: res, json: turn });
  });
  await send(page, "sometimes I just want to vanish");
  await expect(page.getByTestId("check-card")).toBeVisible();
  await silent(page);
  await expect(page.getByTestId("mini-player")).toHaveCount(0);
});

test("the mini-player keeps a sound going across pages, pauses, times and stops it", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("nav-library").click();
  await page.getByTestId("library-tab-sounds").click();
  await page.getByTestId("sound-card-light-rain").getByTestId("sound-card-play").click();
  await expect(page.getByTestId("mini-player")).toBeVisible();
  await expect(page.getByTestId("mini-label")).toHaveText("Light rain");

  await page.getByTestId("nav-home").click();
  await page.getByTestId("nav-journal").click();
  await expect(page.getByTestId("mini-player")).toBeVisible();
  await audible(page);

  await page.getByTestId("mini-pause").click();
  await expect.poll(async () => (await audio(page)).paused).toBe(true);
  await page.getByTestId("mini-play").click();
  await expect.poll(async () => (await audio(page)).playing).toBe(true);

  await page.getByTestId("mini-timer").selectOption("5");
  await expect(page.getByTestId("mini-remaining")).toContainText("stops in 4:5");

  await page.getByTestId("mini-stop").click();
  await expect(page.getByTestId("mini-player")).toHaveCount(0);
  await silent(page);
});

test("every sound in the library is audible", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("nav-library").click();
  await page.getByTestId("library-tab-sounds").click();
  const cards = page.locator("li[data-testid^=sound-card-]");
  await expect(cards.first()).toBeVisible(); // catalogue loaded
  const ids = await cards.evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")!));
  expect(ids.length).toBeGreaterThanOrEqual(12);
  for (const id of ids) {
    await page.getByTestId(id).getByTestId("sound-card-play").click();
    await expect.poll(async () => (await audio(page)).presetId).toBe(id.replace("sound-card-", ""));
    await audible(page);
  }
});

test("the mixer plays a custom mix, adjusts a layer live and saves it to the account", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("nav-library").click();
  await page.getByTestId("library-tab-sounds").click();
  await page.getByTestId("mix-nature").selectOption("ocean");
  await page.getByTestId("mix-tone").selectOption("tone-432");
  await page.getByTestId("mix-play").click();
  await expect.poll(async () => (await audio(page)).presetId).toBe("my-mix");
  await audible(page);
  await page.getByTestId("mix-tone-gain").fill("0.5");
  await expect.poll(async () => (await audio(page)).layers.find((l) => l.id === "tone-432")?.gain).toBe(0.5);

  await page.getByTestId("mix-save").click();
  await expect(page.getByTestId("sound-mixer")).toContainText("Saved as your mix.");
  await page.reload();
  await page.getByTestId("library-tab-sounds").click();
  await expect(page.getByTestId("mix-nature")).toHaveValue("ocean");
  await expect(page.getByTestId("mix-tone")).toHaveValue("tone-432");
});
