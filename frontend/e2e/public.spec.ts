import { expect, test } from "@playwright/test";

import { firstArticleId } from "./helpers";

test("homepage loads with branding, search and AI sections", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Everything happening in AI." })).toBeVisible();
  await expect(page.getByRole("search").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Breaking" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Model releases" })).toBeVisible();
  await expect(page.getByTestId("article-card").first()).toBeVisible();
});

test("main navigation works", async ({ page }) => {
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "Main" });
  await nav.getByRole("link", { name: "Latest" }).click();
  await expect(page.getByRole("heading", { name: "Latest", level: 1 })).toBeVisible();
  await nav.getByRole("link", { name: "Trends" }).click();
  await expect(page.getByRole("heading", { name: "AI trends", level: 1 })).toBeVisible();
  await nav.getByRole("link", { name: "Models", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Model tracker", level: 1 })).toBeVisible();
  await expect(page.getByTestId("model-row").first()).toBeVisible();
  await nav.getByRole("link", { name: "Research radar", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Research radar", level: 1 })).toBeVisible();
  await expect(page.getByTestId("paper-card").first()).toBeVisible();
  await nav.getByRole("link", { name: "AI Agents", exact: true }).click();
  await expect(page).toHaveURL(/\/category\/agents/);
  await expect(page.getByRole("heading", { name: "AI Agents", level: 1 })).toBeVisible();
});

test("search returns results and supports modes", async ({ page }) => {
  await page.goto("/");
  const box = page.getByRole("searchbox").or(page.getByLabel("Search news")).first();
  await box.fill("model");
  await box.press("Enter");
  await expect(page).toHaveURL(/\/search\?q=model/);
  await expect(page.getByTestId("article-card").first()).toBeVisible();
  await page.getByRole("tab", { name: "Semantic" }).click();
  await expect(page.getByTestId("article-card").first()).toBeVisible();
});

test("article detail shows labelled AI summary and original link", async ({ page }) => {
  const id = await firstArticleId(page);
  await page.goto(`/article/${id}`);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const original = page.getByRole("link", { name: /Read the original|Watch on/ });
  await expect(original).toHaveAttribute("href", /^https?:\/\//);
  await expect(original).toHaveAttribute("target", "_blank");
  await expect(page.getByText("AI summary").first()).toBeVisible();
  await expect(page.getByText(/not the publisher.s own wording/)).toBeVisible();
});

test("category filtering by sort and source", async ({ page }) => {
  await page.goto("/category/business");
  await expect(page.getByTestId("article-card").first()).toBeVisible();
  await page.getByRole("tab", { name: "Most important" }).click();
  await expect(page.getByTestId("article-card").first()).toBeVisible();
  const source = page.getByLabel("Source");
  const options = await source.locator("option").allTextContents();
  expect(options.length).toBeGreaterThan(1);
  await source.selectOption({ index: 1 });
  await expect(page.locator("main")).not.toContainText("Something went wrong");
});

test("AI assistant answers with cited sources", async ({ page }) => {
  test.setTimeout(240_000); // answers come from a local model
  await page.goto("/assistant");
  await page.getByLabel("Your question").fill("What new AI models were released recently?");
  await page.getByRole("button", { name: "Ask" }).click();
  const answer = page.getByTestId("assistant-answer");
  await expect(answer).toBeVisible({ timeout: 180_000 });
  await expect(answer.getByRole("heading", { name: "Sources" })).toBeVisible();
});

test("briefing lists items with linked sources", async ({ page }) => {
  await page.goto("/briefing");
  const section = page.getByTestId("briefing-section").first();
  await expect(section).toBeVisible({ timeout: 20_000 });
  await expect(section.getByText("Sources:").first()).toBeVisible();
});

test("open-source tracker shows repositories with a popularity caveat", async ({ page }) => {
  await page.goto("/open-source");
  await expect(page.getByText(/not a measure of quality/)).toBeVisible();
  await expect(page.getByTestId("repo-row").first()).toBeVisible();
});
