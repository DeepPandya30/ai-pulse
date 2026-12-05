import { expect, test } from "@playwright/test";

test("mobile layout uses a single column with a navigation drawer", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Everything happening in AI." })).toBeVisible();
  // Desktop sidebar is hidden; the menu button opens the drawer.
  await expect(page.getByRole("navigation", { name: "Main" })).toBeHidden();
  await page.getByRole("button", { name: "Open navigation" }).click();
  const drawerNav = page.getByRole("dialog").getByRole("navigation", { name: "Main" });
  await expect(drawerNav).toBeVisible();
  await drawerNav.getByRole("link", { name: "Latest" }).click();
  await expect(page.getByRole("heading", { name: "Latest", level: 1 })).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  expect(overflow).toBe(false);
});
