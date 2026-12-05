import { expect, test } from "@playwright/test";

import { firstArticleId, register } from "./helpers";

test("register, sign out, sign back in", async ({ page }) => {
  const { email, password } = await register(page);
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();

  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("wrong-password1");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.locator("main").getByRole("alert")).toContainText("Incorrect email or password");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByRole("heading", { name: "For you" })).toBeVisible();
});

test("bookmark an article and see it on the bookmarks page", async ({ page }) => {
  await register(page);
  const id = await firstArticleId(page);
  await page.goto(`/article/${id}`);
  const title = (await page.getByRole("heading", { level: 1 }).textContent())!.trim();
  await page.getByTestId("bookmark-button").first().click();
  await expect(page.getByTestId("bookmark-button").first()).toHaveAttribute("aria-pressed", "true");
  await page.goto("/bookmarks");
  await expect(page.getByRole("link", { name: title }).first()).toBeVisible();
  // Visiting the article recorded it in reading history.
  await page.getByRole("tab", { name: "Reading history" }).click();
  await expect(page.getByRole("link", { name: title }).first()).toBeVisible();
});

test("protected pages redirect anonymous users to sign in", async ({ page }) => {
  await page.goto("/bookmarks");
  await expect(page).toHaveURL(/\/login\?next=%2Fbookmarks/);
});

test("choosing interests personalizes the feed", async ({ page }) => {
  await register(page);
  await page.getByRole("button", { name: "Agents" }).click();
  await page.getByRole("button", { name: "Save interests" }).click();
  await expect(page.getByText("Preferences saved")).toBeVisible();
  await page.goto("/dashboard");
  await expect(page.getByText(/Why you.re seeing this/).first()).toBeVisible();
});
