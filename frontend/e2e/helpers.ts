import { expect, type Page } from "@playwright/test";

export function uniqueEmail(): string {
  return `e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
}

export async function register(page: Page, email = uniqueEmail(), password = "e2ePass123!") {
  await page.goto("/register");
  await page.getByLabel("Name").fill("E2E Reader");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/profile/);
  return { email, password };
}

export async function firstArticleId(page: Page): Promise<number> {
  const res = await page.request.get("/api/v1/articles?sort=important&limit=1");
  const body = await res.json();
  expect(body.items.length, "the stack needs ingested articles").toBeGreaterThan(0);
  return body.items[0].id;
}
