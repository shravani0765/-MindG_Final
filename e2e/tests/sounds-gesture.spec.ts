/**
 * With the browser's normal rule (sound needs a user gesture), autoplay still works: the send click
 * primes the audio context before the reply arrives.
 */
import { expect, test } from "@playwright/test";

import { openChat, send, signUpAnonymous } from "./helpers";

test.use({ launchOptions: { args: ["--autoplay-policy=user-gesture-required"] } });

test("autoplay starts after a send click under the gesture rule", async ({ page }) => {
  await signUpAnonymous(page);
  await page.getByTestId("nav-settings").click();
  await page.getByTestId("sound-autoplay-toggle").click();
  await openChat(page);
  await send(page, "Assignments are too much.");
  await expect
    .poll(() => page.evaluate(() => (window as unknown as { __mgAudio: { context: () => string; state: () => { playing: boolean } } }).__mgAudio.state().playing))
    .toBe(true);
  expect(await page.evaluate(() => (window as unknown as { __mgAudio: { context: () => string } }).__mgAudio.context())).toBe("running");
});
