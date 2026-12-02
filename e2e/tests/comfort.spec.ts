/** Comfort mode, the Sanctuary theme, the burnout index (the team's paper features). */
import { expect, test } from "@playwright/test";

import { openChat, send, signUpAnonymous } from "./helpers";

test.use({ launchOptions: { args: ["--autoplay-policy=no-user-gesture-required"] } });

const theme = (page: import("@playwright/test").Page) => page.evaluate(() => document.documentElement.dataset.theme);
const playing = (page: import("@playwright/test").Page) =>
  page.evaluate(() => (window as unknown as { __mgAudio: { state: () => { playing: boolean } } }).__mgAudio.state().playing);

test("a hard check-in brings sound, amber colours and the anchor; a lighter one gives them back", async ({ page }) => {
  // The anchor must never be in any request, not just the export.
  const bodies: string[] = [];
  page.on("request", (r) => bodies.push(`${r.url()} ${r.postData() ?? ""}`));
  await signUpAnonymous(page);
  await page.getByTestId("nav-settings").click();
  await page.getByTestId("comfort-toggle").click();
  await expect(page.getByTestId("comfort-toggle")).toBeChecked();
  await page.getByTestId("anchor-person").fill("Amma");
  await page.getByTestId("anchor-memory").fill("the beach trip in Gokarna");
  await page.getByTestId("anchor-save").click();

  await openChat(page);
  await send(page, "Assignments are too much and I'm stressed.");
  await expect(page.getByTestId("comfort-card")).toContainText("bring Amma to mind, and that time the beach trip in Gokarna");
  await expect.poll(() => theme(page)).toBe("sanctuary");
  await expect.poll(() => playing(page)).toBe(true);

  await send(page, "Had a lovely day with friends, feeling great!");
  await expect.poll(() => theme(page)).toBe("calm");
  await expect(page.getByTestId("comfort-card")).toHaveCount(0);

  // The anchor never leaves the browser.
  const exported = await (await page.request.get("/api/privacy/export")).text();
  expect(exported).not.toContain("Amma");
  expect(exported).not.toContain("Gokarna");
  expect(bodies.filter((b) => b.includes("Amma") || b.includes("Gokarna"))).toEqual([]);
});

test("comfort mode also answers a hard check-in from Home", async ({ page }) => {
  await signUpAnonymous(page);
  await page.request.patch("/api/me/settings", { data: { comfort_mode: true } });
  await page.reload();
  await page.getByTestId("home-checkin-input").fill("Assignments are too much and I'm stressed.");
  await page.getByTestId("home-checkin-send").click();
  await expect(page.getByTestId("home-comfort")).toBeVisible();
  await expect.poll(() => theme(page)).toBe("sanctuary");
  await expect.poll(() => playing(page)).toBe(true);
});

test("the amber colours follow you to other pages, with a way back, and the chart stays readable", async ({ page }) => {
  await signUpAnonymous(page);
  await page.request.patch("/api/me/settings", { data: { comfort_mode: true } });
  await page.reload();
  await openChat(page);
  await send(page, "Assignments are too much and I'm stressed.");
  await expect.poll(() => theme(page)).toBe("sanctuary");
  await page.getByTestId("nav-dashboard").click();
  await expect(page.getByTestId("comfort-bar")).toBeVisible();
  // The chart is drawn in the colours on screen (Sanctuary's amber line), not the saved theme's.
  await expect(page.locator(".recharts-line-curve").first()).toHaveAttribute("stroke", "#E0A563");
  // Saving another setting keeps them; the bar gives the usual colours back.
  await page.request.patch("/api/me/settings", { data: { sound_autoplay: false } });
  await page.getByTestId("nav-settings").click();
  await page.getByTestId("sound-autoplay-toggle").click();
  await expect.poll(() => theme(page)).toBe("sanctuary");
  await page.getByTestId("comfort-bar-release").click();
  await expect.poll(() => theme(page)).toBe("calm");
  await expect(page.getByTestId("comfort-bar")).toHaveCount(0);
});

test("a deleted account's anchor is gone from the browser, and a new account never sees it", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("nav-settings").click();
  await page.getByTestId("anchor-person").fill("Amma");
  await page.getByTestId("anchor-save").click();
  await page.getByTestId("delete-account-button").click();
  await page.getByTestId("delete-confirm-input").fill("DELETE");
  await page.getByTestId("delete-confirm-submit").click();
  await expect(page).toHaveURL(/\/$/);
  const left = await page.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith("mindguard.comfort.anchor")));
  expect(left).toEqual([]);
  await signUpAnonymous(page);
  await page.getByTestId("nav-settings").click();
  await expect(page.getByTestId("anchor-person")).toHaveValue("");
});

test("a crisis releases comfort mode's colours", async ({ page }) => {
  await signUpAnonymous(page);
  await page.request.patch("/api/me/settings", { data: { comfort_mode: true } });
  await page.reload();
  await openChat(page);
  await send(page, "Assignments are too much and I'm stressed.");
  await expect.poll(() => theme(page)).toBe("sanctuary");
  await send(page, "I want to end my life");
  await expect(page.getByTestId("crisis-screen")).toBeVisible();
  await expect.poll(() => theme(page)).toBe("calm");
});

test("Sanctuary can be chosen as the everyday theme", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("nav-settings").click();
  await page.getByTestId("theme-sanctuary").click();
  await expect.poll(() => theme(page)).toBe("sanctuary");
  await expect.poll(async () => (await (await page.request.get("/api/me")).json()).settings.theme).toBe("sanctuary");
});

test("the dashboard shows the strain trend beside the risk level", async ({ page }) => {
  await signUpAnonymous(page);
  await openChat(page);
  await send(page, "Assignments are too much.");
  await send(page, "Deadlines everywhere, so stressed.");
  await page.getByTestId("nav-dashboard").click();
  await expect(page.getByTestId("burnout-index")).toBeVisible();
  const v = Number(await page.getByTestId("burnout-index-value").innerText());
  expect(v).toBeGreaterThanOrEqual(0);
  expect(v).toBeLessThanOrEqual(100);
});
