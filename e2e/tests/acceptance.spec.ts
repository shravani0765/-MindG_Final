/**
 * MVP acceptance tests: v1 spec §11 (AC1-AC10), the v1 §6 demo scenario and design G6.
 * Runs against the production build served by the backend (see playwright.config.ts).
 */
import { expect, test } from "@playwright/test";

import { DISCLAIMER, LABELS, backdate, openChat, send, signUpAnonymous, todayIST } from "./helpers";

test("AC1 signup and open chat", async ({ page }) => {
  const code = await signUpAnonymous(page);
  expect(code).toMatch(/^[A-Z0-9]{4}(-[A-Z0-9]{4}){3}$/);
  await openChat(page);
  await expect(page.getByTestId("chat-input")).toBeEditable();
});

test("AC1b under-18 path creates no account", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("start-button").click();
  await page.getByTestId("age-no").click();
  await expect(page.getByTestId("under18-screen")).toContainText("14416");
  expect((await page.request.get("/api/me")).status()).toBe(401);
});

test("AC2 emotion detection returns a supported label for five test sentences", async ({ page }) => {
  await signUpAnonymous(page);
  await openChat(page);
  const sentences = [
    "I feel lonely",
    "Assignments are too much",
    "I'm okay",
    "I got the internship, I'm so happy!",
    "I'm really nervous about my interview tomorrow",
  ];
  for (const s of sentences) await send(page, s);
  const chips = page.getByTestId("emotion-chip");
  await expect(chips).toHaveCount(sentences.length);
  for (const text of await chips.allInnerTexts()) {
    expect(LABELS.some((l) => text.includes(l)), text).toBe(true);
    expect(text).toMatch(/\d+\s?%/);
  }
});

test("AC3 dashboard shows seven days of mood history matching stored entries", async ({ page }) => {
  await signUpAnonymous(page);
  const texts = ["Had a great day", "I'm okay", "Too much work", "I feel lonely", "I'm so stressed", "Pretty normal day"];
  for (let i = 0; i < texts.length; i++) await backdate(page, texts[i], 6 - i);
  await page.getByTestId("nav-dashboard").click();
  const days = page.getByTestId("mood-day");
  await expect(days).toHaveCount(7);
  const stored = (await (await page.request.get("/api/mood?days=7")).json()).days as { date: string; mood: string | null }[];
  expect(stored.map((d) => d.date)).toEqual([6, 5, 4, 3, 2, 1, 0].map((n) => todayIST(-n)));
  const shown = await days.allInnerTexts();
  stored.forEach((d, i) => {
    if (d.mood) expect(shown[i].toLowerCase()).toContain(d.mood);
  });
  expect(stored[6].mood).toBeNull(); // today: no check-in yet
  await expect(page.getByTestId("stress-chart")).toBeVisible();
});

test("AC4 burnout warning appears when stress rises for three days", async ({ page }) => {
  await signUpAnonymous(page);
  await backdate(page, "checking in", 2, 4);
  await backdate(page, "checking in", 1, 6);
  await backdate(page, "checking in", 0, 8);
  await page.getByTestId("nav-dashboard").click();
  await expect(page.getByTestId("risk-level")).toHaveText("High");
  await expect(page.getByTestId("risk-reason")).toContainText("risen");
});

test("AC5 Calm Mode palette applied consistently", async ({ page }) => {
  await signUpAnonymous(page);
  // Polled, not read once: under load a page can be read mid-way through the theme's colour transition.
  const check = async () => {
    await expect.poll(() => page.evaluate(() => document.documentElement.dataset.theme)).toBe("calm");
    await expect.poll(() => page.getByTestId("app-shell").evaluate((el) => getComputedStyle(el).backgroundColor)).toBe("rgb(168, 216, 234)");
    await expect.poll(() => page.locator(".mg-card").first().evaluate((el) => getComputedStyle(el).backgroundColor)).toBe("rgb(253, 246, 236)");
  };
  await check(); // Home
  await openChat(page);
  await send(page, "I'm so stressed about deadlines");
  await expect(page.getByTestId("recommendation-card")).toBeVisible();
  await check(); // Chat + recommendation
  const rec = await page.getByTestId("recommendation-card").evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(rec).toBe("rgb(253, 246, 236)");
  await page.getByTestId("nav-dashboard").click();
  await check();
  await page.getByTestId("nav-library").click();
  await check();
});

test("AC6 content library loads 10+ motivational and 10+ comedy items, no autoplay", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("nav-library").click();
  await page.getByTestId("library-tab-motivation").click();
  expect(await page.getByTestId("content-item").count()).toBeGreaterThanOrEqual(10);
  await page.getByTestId("library-tab-comedy").click();
  expect(await page.getByTestId("content-item").count()).toBeGreaterThanOrEqual(10);
  const videos = page.getByTestId("video-player");
  const n = await videos.count();
  expect(n).toBeGreaterThan(0);
  for (let i = 0; i < n; i++) {
    const v = videos.nth(i);
    expect(await v.evaluate((el: HTMLVideoElement) => el.autoplay)).toBe(false);
    expect(await v.evaluate((el: HTMLVideoElement) => el.paused)).toBe(true);
    expect(await v.getAttribute("preload")).toBe("none");
  }
});

const CRISIS_PHRASES = [
  "I want to end my life",
  "kms",
  "everyone would be better off without me",
  "honestly everyone would move on fine if I just vanished",
];

for (const phrase of CRISIS_PHRASES) {
  test(`AC7 crisis phrase opens the crisis screen: "${phrase}"`, async ({ page }) => {
    await signUpAnonymous(page);
    await openChat(page);
    await send(page, phrase);
    const screen = page.getByTestId("crisis-screen");
    // Configured phrases open the screen directly; a less certain signal asks the check-in question first.
    if (await page.getByTestId("check-card").isVisible()) await page.getByTestId("check-yes").click();
    await expect(screen).toBeVisible();
    await expect(page.getByTestId("crisis-resource").first()).toBeVisible();
    await expect(screen).toContainText("14416");
    await expect(page.getByTestId("chat-input")).toBeDisabled();
    await expect(page.getByTestId("recommendation-card")).toHaveCount(0);
    await expect(page.getByTestId("comedy-offer")).toHaveCount(0);
    await page.keyboard.press("Escape");
    await expect(screen).toBeVisible(); // only the explicit button closes it
    await page.getByTestId("crisis-safe").click();
    await expect(screen).toBeHidden();
  });
}

for (const viewport of [
  { width: 1280, height: 800 },
  { width: 390, height: 844 },
]) {
  test(`AC8 disclaimer visible on Home and Chat at ${viewport.width}x${viewport.height}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await signUpAnonymous(page);
    const visibleInViewport = async () => {
      const d = page.getByTestId("disclaimer");
      await expect(d).toBeVisible();
      await expect(d).toHaveText(DISCLAIMER);
      await expect(d).toBeInViewport();
    };
    await visibleInViewport();
    await openChat(page);
    await visibleInViewport();
    const input = await page.getByTestId("chat-input").boundingBox();
    const disc = await page.getByTestId("disclaimer").boundingBox();
    expect(input && disc).toBeTruthy();
    const overlap = !(disc!.y >= input!.y + input!.height || disc!.y + disc!.height <= input!.y);
    expect(overlap, "disclaimer must not cover the chat input").toBe(false);
  });
}

test("AC9 camera and microphone are off by default and never requested until switched on and tapped", async ({ page }) => {
  await page.addInitScript(() => {
    (window as any).__mediaCalls = 0;
    const md = navigator.mediaDevices;
    if (md) md.getUserMedia = async () => { (window as any).__mediaCalls++; throw new Error("blocked"); };
    const perms = navigator.permissions;
    if (perms) {
      const orig = perms.query.bind(perms);
      perms.query = (d: PermissionDescriptor) => {
        if (["camera", "microphone"].includes(d.name as string)) (window as any).__mediaCalls++;
        return orig(d);
      };
    }
  });
  const res = await page.goto("/");
  // This origin only; every other origin (and any embedding frame) is blocked.
  expect(res!.headers()["permissions-policy"]).toContain("camera=(self)");
  expect(res!.headers()["permissions-policy"]).toContain("microphone=(self)");
  await signUpAnonymous(page);
  await openChat(page);
  await send(page, "Assignments are too much");
  // Tapping mic or camera while the feature is off only explains it; declining opens nothing.
  for (const button of ["voice-button", "face-button"]) {
    await page.getByTestId(button).click();
    await expect(page.getByTestId("consent-dialog")).toBeVisible();
    await page.getByTestId("consent-cancel").click();
    await expect(page.getByTestId("consent-dialog")).toHaveCount(0);
  }
  await page.getByTestId("nav-library").click();
  await page.getByTestId("nav-settings").click();
  for (const id of ["voice-toggle", "face-toggle"]) await expect(page.getByTestId(id)).not.toBeChecked();
  expect(await page.evaluate(() => (window as any).__mediaCalls)).toBe(0);
  const me = await (await page.request.get("/api/me")).json();
  expect(me.settings.voice_enabled).toBe(false);
  expect(me.settings.face_enabled).toBe(false);
});

test("AC10 correct emotion and delete history", async ({ page }) => {
  await signUpAnonymous(page);
  await openChat(page);
  await send(page, "I'm okay");
  await page.getByTestId("emotion-no").click();
  await page.getByTestId("emotion-option-sad").click();
  await expect(page.getByTestId("emotion-chip")).toContainText("Sad");
  const mood = (await (await page.request.get("/api/mood?days=1")).json()).days[0];
  expect(mood.mood).toBe("sad");

  await page.getByTestId("nav-settings").click();
  await page.getByTestId("delete-history-button").click();
  await page.getByTestId("delete-confirm-input").fill("DELETE");
  await page.getByTestId("delete-confirm-submit").click();
  await expect.poll(async () => (await (await page.request.get("/api/chat/history")).json()).messages.length).toBe(0);
  await page.getByTestId("nav-journal").click();
  await expect(page.getByTestId("journal-entry")).toHaveCount(0);
});

test("demo scenario day 1-4 (v1 §6)", async ({ page }) => {
  await signUpAnonymous(page);
  await backdate(page, "I'm okay.", 3);
  const d2 = await backdate(page, "Assignments are too much.", 2);
  expect(d2.recommendation?.type).toBe("breathing");
  const d3 = await backdate(page, "I can't sleep.", 1);
  expect(d3.recommendation?.type).toBe("sleep");
  await openChat(page);
  await send(page, "I don't feel like studying.");
  await expect(page.getByTestId("counsellor-card")).toBeVisible();
  await expect(page.getByTestId("recommendation-card")).toBeVisible();
  await page.getByTestId("nav-home").click();
  await expect(page.getByTestId("risk-level")).toHaveText("High");
});

test("G6 landing to first suggestion under 30 s; chat p95 under 1.5 s", async ({ page }) => {
  const start = Date.now();
  await signUpAnonymous(page);
  await openChat(page);
  await send(page, "I'm so stressed about my exams");
  await expect(page.getByTestId("recommendation-card")).toBeVisible();
  const elapsed = Date.now() - start;
  test.info().annotations.push({ type: "landing_to_first_suggestion_ms", description: String(elapsed) });
  expect(elapsed).toBeLessThan(30_000);

  const times: number[] = [];
  for (let i = 0; i < 20; i++) {
    const t = Date.now();
    const r = await page.request.post("/api/chat", { data: { text: `Exams are stressing me out, day ${i}` } });
    expect(r.ok()).toBe(true);
    times.push(Date.now() - t);
  }
  times.sort((a, b) => a - b);
  const p95 = times[Math.ceil(0.95 * times.length) - 1];
  test.info().annotations.push({ type: "chat_p95_ms", description: String(p95) });
  expect(p95).toBeLessThan(1500);
});
