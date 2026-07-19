import { expect, test } from "@playwright/test";

test("home empty path still exposes page-state-empty class via EmptyState", async ({ page }) => {
  await page.route("**/api/agent/summary", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ agent: null }),
    });
  });
  await page.goto("/");
  await expect(page.locator(".page-state-empty")).toBeVisible();
  await expect(page.locator(".pixel-empty")).toBeVisible();
});
