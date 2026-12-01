/** Face check-in with Chromium's default fake camera (a moving test pattern: no face in view). */
import { expect, test } from "@playwright/test";

import { openChat, signUpAnonymous } from "./helpers";

test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

test("face: no face found says so, the camera closes and nothing is attached", async ({ page }) => {
  await signUpAnonymous(page);
  await openChat(page);
  await page.getByTestId("face-button").click();
  await page.getByTestId("consent-accept").click();
  await expect(page.getByTestId("face-noface")).toBeVisible({ timeout: 30_000 });
  expect(await page.evaluate(() => (document.querySelector("[data-testid=face-dialog] video") as HTMLVideoElement | null)?.srcObject ?? null)).toBeNull();
  await page.getByTestId("face-discard").click();
  await expect(page.getByTestId("reading-face")).toHaveCount(0);
});
