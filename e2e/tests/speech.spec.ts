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
  page.on("request", (r) => {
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
