/** The development banner that says when the trained models are missing (docs/SETUP.md). */
import { expect, test } from "@playwright/test";

import { signUpAnonymous } from "./helpers";

test("no banner when the trained models are loaded", async ({ page }) => {
  await signUpAnonymous(page);
  await expect(page.getByTestId("models-banner")).toHaveCount(0);
});

test("banner when the app is running on its keyword and pattern fallbacks", async ({ page }) => {
  await page.route("**/api/meta", async (route) => {
    const res = await route.fetch();
    const meta = await res.json();
    await route.fulfill({ response: res, json: { ...meta, models: { emotion: "keyword", crisis: "patterns", speech_to_text: false } } });
  });
  await signUpAnonymous(page);
  await expect(page.getByTestId("models-banner")).toContainText("Running without the trained models");
  await expect(page.getByTestId("models-banner")).toContainText("make models");
});
