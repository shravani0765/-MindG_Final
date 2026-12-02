/**
 * Roadmap V3: Home answers in place (crisis still goes to Chat), one-tap moods, quick calm, and
 * optional sound in the exercises (chimes, backgrounds that stop with the exercise).
 */
import { expect, test, type Page } from "@playwright/test";

import { signUpAnonymous, todayIST } from "./helpers";

test.use({ launchOptions: { args: ["--autoplay-policy=no-user-gesture-required"] } });

type Audio = { playing: boolean; label: string | null; timerEndsAt: number | null; cues: { kind: string }[]; level: number };
const audio = (page: Page): Promise<Audio> =>
  page.evaluate(() => {
    const a = (window as unknown as { __mgAudio: { state: () => object; cues: () => { kind: string }[]; level: () => number } }).__mgAudio;
    return { ...a.state(), cues: a.cues(), level: a.level() } as Audio;
  });

test("Home shows the reply in place, and Continue in chat carries on there", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("home-checkin-input").fill("Assignments are too much.");
  await page.getByTestId("home-checkin-send").click();
  await expect(page.getByTestId("home-reply")).toContainText("Assignments are too much.");
  await expect(page.getByTestId("home-reply-text")).not.toBeEmpty();
  await expect(page.getByTestId("mood-sound-card")).toBeVisible();
  await expect(page.getByTestId("home-checkin-input")).toHaveValue("");
  await page.getByTestId("home-continue-chat").click();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByTestId("msg-user").last()).toContainText("Assignments are too much.");
});

test("a crisis check-in from Home still opens the crisis screen straight away", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("home-checkin-input").fill("I want to end my life");
  await page.getByTestId("home-checkin-send").click();
  await expect(page.getByTestId("crisis-screen")).toBeVisible();
  await expect(page.getByTestId("home-reply")).toHaveCount(0);
});

test("a check-in question from Home goes to Chat's check card", async ({ page }) => {
  await signUpAnonymous(page);
  // Stubbed: the real classifier's choice of tier isn't the subject here. The stored message is a
  // normal reply, so today's history (which Chat loads) is patched the same way.
  let checkId = "";
  await page.route("**/api/chat", async (route) => {
    const res = await route.fetch();
    const turn = await res.json();
    turn.reply.kind = "check";
    checkId = turn.reply.id;
    turn.crisis = { level: "concern", tier: "check", country: "IN", resources: [] };
    turn.sound = null;
    await route.fulfill({ response: res, json: turn });
  });
  await page.route("**/api/chat/history**", async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    for (const m of body.messages) if (m.id === checkId) m.kind = "check";
    await route.fulfill({ response: res, json: body });
  });
  await page.getByTestId("home-checkin-input").fill("sometimes I just want to vanish");
  await page.getByTestId("home-checkin-send").click();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByTestId("check-card")).toBeVisible();
  await expect(page.getByTestId("home-reply")).toHaveCount(0);
});

test("one tap logs today's mood and offers a matching sound", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("quick-mood-sad").click();
  await expect(page.getByTestId("quick-mood-status")).toContainText("Logged as Sad");
  await expect(page.getByTestId("mood-sound-label")).toHaveText("Warm rain + 121 Hz");
  const days = (await (await page.request.get("/api/mood?days=1")).json()).days;
  expect(days.find((d: { date: string }) => d.date === todayIST()).mood).toBe("sad");
});

test("quick calm starts rain with a five-minute timer", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("quick-calm-rain").click();
  await expect(page.getByTestId("mini-label")).toContainText("Light rain");
  await expect(page.getByTestId("mini-remaining")).toContainText(/stops in 4:5\d/);
});

test("breathing: chimes on every breath when switched on, remembered on the account", async ({ page }) => {
  await signUpAnonymous(page);
  await page.goto("/exercise/ex-breathing");
  await page.getByTestId("exercise-cues").check();
  await page.getByRole("button", { name: "Begin" }).click();
  await expect.poll(async () => (await audio(page)).cues.map((c) => c.kind).join(","), { timeout: 8000 }).toContain("inhale,exhale");
  const me = await (await page.request.get("/api/me")).json();
  expect(me.settings.exercise_sound_cues).toBe(true);
});

test("breathing background plays during the exercise and stops when you leave", async ({ page }) => {
  await signUpAnonymous(page);
  await page.goto("/exercise/ex-breathing");
  await page.getByTestId("exercise-background").selectOption("light-rain");
  await expect.poll(async () => (await audio(page)).playing).toBe(true);
  await page.getByRole("button", { name: "Back" }).click();
  await expect.poll(async () => (await audio(page)).playing).toBe(false);
});

test("grounding: a soft tone between steps when cues are on", async ({ page }) => {
  await signUpAnonymous(page);
  await page.goto("/exercise/ex-grounding");
  await page.getByTestId("exercise-cues").check();
  await page.getByRole("button", { name: "Next" }).click();
  await expect.poll(async () => (await audio(page)).cues.map((c) => c.kind)).toContain("step");
});

test("sleep story: night rain in the background fades when you finish", async ({ page }) => {
  await signUpAnonymous(page);
  await page.goto("/exercise/story-night-train");
  await page.getByTestId("exercise-background").selectOption("sleep-rain");
  await expect.poll(async () => (await audio(page)).playing).toBe(true);
  await expect.poll(async () => (await audio(page)).level, { timeout: 5000 }).toBeGreaterThan(0.001);
  await page.getByRole("button", { name: "I'm done" }).click();
  await page.waitForTimeout(1500);
  expect((await audio(page)).level).toBeGreaterThan(0.0003); // still fading, not cut off
  await expect.poll(async () => (await audio(page)).level, { timeout: 12_000 }).toBeLessThan(0.0005);
});
