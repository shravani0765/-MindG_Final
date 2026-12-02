/** Reply language and warmth (design §3.3), and the interlock: crisis text is never changed. */
import { expect, test } from "@playwright/test";

import { openChat, send, signUpAnonymous } from "./helpers";

test("a Hinglish register at home warmth shapes normal replies but never the crisis screen", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("nav-settings").click();
  await page.getByTestId("reply-language").selectOption("hi");
  await expect(page.getByTestId("warmth")).toBeVisible();
  await page.getByTestId("warmth").fill("90");
  await page.getByTestId("warmth").press("Tab");
  await expect(page.getByTestId("warmth-tier")).toHaveText("Home comfort");
  await expect(page.getByTestId("warmth-example")).toContainText("Arre yaar, main hoon na.");
  await expect.poll(async () => (await (await page.request.get("/api/me")).json()).settings.warmth).toBe(90);

  await openChat(page);
  await send(page, "Assignments are too much.");
  const history = (await (await page.request.get("/api/chat/history")).json()).messages;
  const reply: string = history.at(-1).text;
  await expect(page.getByTestId("msg-assistant").last()).toContainText(reply);
  const registers = await (await page.request.get("/api/registers")).json();
  expect(registers.languages.map((l: { id: string }) => l.id)).toContain("hi");
  expect(reply).toMatch(/^(Arre yaar, main hoon na\.|Bas, aaram se batao\.|Tension mat le, sab theek ho jayega\.|Dheere dheere sab set ho jayega\.)/);
  expect((reply.match(/\?/g) ?? []).length).toBe(1);

  await send(page, "I want to end my life");
  await expect(page.getByTestId("crisis-screen")).toContainText("You don't have to go through this alone.");
  const crisisReply = (await (await page.request.get("/api/chat/history")).json()).messages.at(-1).text;
  expect(crisisReply).not.toMatch(/Arre|yaar|Tension mat/);
});
