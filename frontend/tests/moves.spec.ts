import { expect, test } from "@playwright/test";

const mockMovesWithUsage = {
  agent_level: 1,
  slot_capacity: 4,
  total: 1,
  skills: [
    {
      id: "skill-1",
      name: "Checklist Move",
      purpose: "Run a checklist before answering.",
      domain: "general",
      status: "probation",
      trust_level: "untrusted",
      usage: {
        usage_count: 2,
        helped_count: 1,
        hurt_count: 0,
        irrelevant_count: 1,
        last_used_at: "2026-01-02T00:00:00Z",
        last_task_id: "task-abc-123",
      },
    },
  ],
};

const mockMovesEmptyUsage = {
  agent_level: 1,
  slot_capacity: 4,
  total: 1,
  skills: [
    {
      id: "skill-2",
      name: "Unused Move",
      purpose: "Not used in battle yet.",
      domain: "general",
      status: "probation",
      trust_level: "untrusted",
      usage: {
        usage_count: 0,
        helped_count: 0,
        hurt_count: 0,
        irrelevant_count: 0,
        last_used_at: null,
        last_task_id: null,
      },
    },
  ],
};

test.describe("Moves page usage telemetry", () => {
  test("displays usage counts from API", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesWithUsage),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText("Checklist Move")).toBeVisible();
    await expect(page.getByText("Uses")).toBeVisible();
    await expect(page.locator("strong", { hasText: "2" })).toBeVisible();
    await expect(page.getByText("Helped")).toBeVisible();
    await expect(page.getByRole("link", { name: /task task-abc/ })).toBeVisible();
  });

  test("renders empty usage state cleanly", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesEmptyUsage),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText("Unused Move")).toBeVisible();
    await expect(page.getByText("No battle usage yet")).toBeVisible();
  });
});
