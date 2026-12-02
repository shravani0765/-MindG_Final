/**
 * Spoken replies with the real Kokoro model, in the browser, from MindGuard's own origin only.
 * Slow on first run (the 92 MB model loads into WebAssembly).
 */
import { expect, test, type Page } from "@playwright/test";

import { openChat, send, signUpAnonymous } from "./helpers";

test.use({ launchOptions: { args: ["--autoplay-policy=no-user-gesture-required"] } });
test.setTimeout(180_000);

const tts = (page: Page) =>
  page.evaluate(() => {
    const t = (window as unknown as { __mgTTS: { state: () => { status: string; error: string | null }; stats: () => { ms: number; audioSec: number }[] } }).__mgTTS;
    return { ...t.state(), stats: t.stats() };
  });

test("Read aloud speaks a normal reply on the device, with no third-party request", async ({ page, baseURL }) => {
  const foreign: string[] = [];
  // Context-wide, so the speech worker's own requests are watched too.
  page.context().on("request", (r) => {
    if (!r.url().startsWith(baseURL!) && !r.url().startsWith("data:") && !r.url().startsWith("blob:")) foreign.push(r.url());
  });
  const cspErrors: string[] = [];
  page.on("console", (m) => {
    if (/Content Security Policy|Refused to/i.test(m.text())) cspErrors.push(m.text());
  });

  await signUpAnonymous(page);
  await openChat(page);
  await send(page, "Assignments are too much.");
  await page.getByTestId("speak-reply").last().click();
  await expect.poll(async () => (await tts(page)).stats.length, { timeout: 150_000 }).toBeGreaterThan(0);
  const s = await tts(page);
  expect(s.error).toBeNull();
  expect(s.stats[0]!.audioSec).toBeGreaterThan(0.5);
  expect(foreign).toEqual([]);
  expect(cspErrors).toEqual([]);
});

test("Read replies aloud speaks each new normal reply by itself", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("nav-settings").click();
  await page.getByTestId("speak-replies-toggle").click();
  await expect(page.getByTestId("speak-replies-toggle")).toBeChecked();
  await openChat(page);
  await send(page, "Assignments are too much.");
  await expect.poll(async () => (await tts(page)).stats.length, { timeout: 150_000 }).toBeGreaterThan(0);
});

test("a crisis reply is never offered for reading aloud", async ({ page }) => {
  await signUpAnonymous(page);
  await openChat(page);
  await send(page, "I want to end my life");
  await expect(page.getByTestId("crisis-screen")).toBeVisible();
  await page.getByTestId("crisis-safe").click();
  await expect(page.getByTestId("msg-assistant").last()).toBeVisible();
  await expect(page.getByTestId("msg-assistant").last().getByTestId("speak-reply")).toHaveCount(0);
});

test("with Read replies aloud on, a crisis reply is still never spoken", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("nav-settings").click();
  await page.getByTestId("speak-replies-toggle").click();
  await expect(page.getByTestId("speak-replies-toggle")).toBeChecked();
  await openChat(page);
  await send(page, "I want to end my life");
  await expect(page.getByTestId("crisis-screen")).toBeVisible();
  await page.waitForTimeout(2000);
  const s = await tts(page);
  expect(s.status).toBe("idle");
  expect(s.stats).toEqual([]);
});

test("the page stays responsive while a reply is spoken, and Stop is immediate", async ({ page }) => {
  await signUpAnonymous(page);
  await openChat(page);
  await send(page, "Assignments are too much and I can't keep up with any of it this week.");
  // The model runs in a worker: the page itself should see no long freeze while it speaks.
  await page.evaluate(() => {
    const w = window as unknown as { __longest: number };
    w.__longest = 0;
    new PerformanceObserver((list) => {
      for (const e of list.getEntries()) w.__longest = Math.max(w.__longest, e.duration);
    }).observe({ type: "longtask", buffered: false });
  });
  await page.getByTestId("speak-reply").last().click();
  await expect.poll(async () => (await tts(page)).status, { timeout: 150_000 }).toBe("speaking");
  await page.getByTestId("speak-reply").last().click(); // Stop
  await expect.poll(async () => (await tts(page)).status, { timeout: 500 }).toBe("idle");
  const longest = await page.evaluate(() => (window as unknown as { __longest: number }).__longest);
  expect(longest).toBeLessThan(500);
});

test("if the voice can't start, the reply says so", async ({ page }) => {
  await page.context().route("**/models/tts/**/voices/*.bin", (route) => route.fulfill({ status: 404, body: "" }));
  await signUpAnonymous(page);
  await openChat(page);
  await send(page, "Assignments are too much.");
  await page.getByTestId("speak-reply").last().click();
  await expect(page.getByTestId("speak-error")).toBeVisible({ timeout: 30_000 });
  expect((await tts(page)).status).toBe("error");
});
