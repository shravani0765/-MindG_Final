import { expect, type Page } from "@playwright/test";

export const LABELS = ["Happy", "Sad", "Angry", "Anxious", "Stressed", "Normal"];
export const DISCLAIMER = "MindGuard is for support, not medical diagnosis. If you feel unsafe, please seek immediate help.";

/** Today's date in Asia/Kolkata (the browser and account time zone in these tests), as YYYY-MM-DD. */
export function todayIST(offsetDays = 0): string {
  const now = new Date(Date.now() + offsetDays * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(now);
}

/** Fresh anonymous account through the real onboarding UI. Ends on Home. */
export async function signUpAnonymous(page: Page): Promise<string> {
  await page.goto("/");
  await page.getByTestId("start-button").click();
  await page.getByTestId("age-yes").click();
  await page.getByTestId("consent-checkbox").check();
  await page.getByTestId("consent-continue").click();
  await page.getByTestId("signup-anonymous").click();
  const code = (await page.getByTestId("recovery-code").innerText()).trim();
  await page.getByTestId("recovery-saved").click();
  await expect(page.getByTestId("nav-home")).toBeVisible();
  return code;
}

export async function openChat(page: Page) {
  await page.getByTestId("nav-chat").click();
  await expect(page.getByTestId("chat-input")).toBeVisible();
}

/** Sends a chat message and waits for the assistant's reply (or the crisis screen). */
export async function send(page: Page, text: string) {
  const before = await page.getByTestId("msg-assistant").count();
  await page.getByTestId("chat-input").fill(text);
  await page.getByTestId("chat-send").click();
  await expect
    .poll(async () => (await page.getByTestId("msg-assistant").count()) > before || (await page.getByTestId("crisis-screen").isVisible()), {
      timeout: 15_000,
    })
    .toBe(true);
}

/** Backdated check-in through the demo-only API (shares the page's session cookie). */
export async function backdate(page: Page, text: string, daysAgo: number, stress?: number) {
  const r = await page.request.post("/api/dev/checkin", {
    data: { text, date: todayIST(-daysAgo), ...(stress ? { stress_level: stress } : {}) },
  });
  expect(r.ok(), await r.text()).toBe(true);
  return r.json();
}
