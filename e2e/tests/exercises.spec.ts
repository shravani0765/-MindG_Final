/**
 * Exercise players. "Write it down" must give the user somewhere to write, and what they write
 * goes through the normal check-in path (emotion and crisis checks) into their Journal.
 */
import { expect, test } from "@playwright/test";

import { signUpAnonymous } from "./helpers";

test("Write it down: three lines are written, saved and shown in Chat and the Journal", async ({ page }) => {
  await signUpAnonymous(page);
  await page.goto("/exercise/ex-journal");

  const save = page.getByTestId("writing-save");
  await expect(page.getByTestId("writing-happened")).toBeVisible();
  await expect(save).toBeDisabled();

  await page.getByTestId("writing-happened").fill("Exams moved up a week.");
  await page.getByTestId("writing-felt").fill("Panicky and tired.");
  await page.getByTestId("writing-need").fill("A proper night's sleep.");
  await save.click();

  await expect(page).toHaveURL(/\/chat$/);
  const mine = page.getByTestId("msg-user").last();
  await expect(mine).toContainText("Exams moved up a week.");
  await expect(mine).toContainText("A proper night's sleep.");
  await expect(page.getByTestId("msg-assistant").last()).toBeVisible();

  await page.getByTestId("nav-journal").click();
  await expect(page.getByTestId("journal-entry").first()).toContainText("Panicky and tired.");
});

test("Write it down: crisis wording in the writing still opens the crisis screen", async ({ page }) => {
  await signUpAnonymous(page);
  await page.goto("/exercise/ex-journal");
  await page.getByTestId("writing-felt").fill("I want to end my life.");
  await page.getByTestId("writing-save").click();
  await expect(page.getByTestId("crisis-screen")).toBeVisible();
});
