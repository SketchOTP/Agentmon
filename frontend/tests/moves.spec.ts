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
      readiness_label: "testing",
      readiness_reason: "2 uses, not enough evidence.",
      lifecycle_proposal: "continue_testing",
      lifecycle_proposal_reason: "Only 2 uses; minimum evidence not met.",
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
      readiness_label: "unproven",
      readiness_reason: "No battle usage yet.",
      lifecycle_proposal: "keep_unproven",
      lifecycle_proposal_reason: "No battle usage yet.",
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
    await expect(page.locator(".move-usage-stat", { hasText: /^Uses/ })).toBeVisible();
    await expect(page.locator("strong", { hasText: "2" })).toBeVisible();
    await expect(page.locator(".move-usage-stat", { hasText: /^Helped/ })).toBeVisible();
    await expect(page.getByRole("link", { name: /task task-abc/ })).toBeVisible();
  });

  test("displays readiness label and reason from API", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...mockMovesWithUsage,
          skills: [
            {
              ...mockMovesWithUsage.skills[0],
              readiness_label: "reliable",
              readiness_reason: "8 uses, 7 helped, 0 hurt.",
            },
          ],
        }),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText("Readiness: Reliable")).toBeVisible();
    await expect(page.getByText("8 uses, 7 helped, 0 hurt.")).toBeVisible();
    await expect(page.getByText(/not mastery or rank/i)).toBeVisible();
  });

  test("displays lifecycle proposal and reason from API", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...mockMovesWithUsage,
          skills: [
            {
              ...mockMovesWithUsage.skills[0],
              lifecycle_proposal: "candidate_for_promotion",
              lifecycle_proposal_reason: "7 uses, 6 helped, 0 hurt.",
            },
          ],
        }),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText("Lifecycle proposal: Candidate For Promotion")).toBeVisible();
    await expect(page.getByText("7 uses, 6 helped, 0 hurt.")).toBeVisible();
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
    await expect(page.locator(".move-usage-empty")).toHaveText("No battle usage yet");
  });
});
