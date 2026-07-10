import { expect, test } from "@playwright/test";

const mockGraph = {
  nodes: [
    {
      id: "agent-1",
      label: "Agent",
      display_name: "TestMon",
      properties: { name: "TestMon", level: 1 },
    },
    {
      id: "task-1",
      label: "Task",
      display_name: "Task:task-1",
      properties: { status: "done", domain: "general" },
    },
  ],
  edges: [
    {
      source: "agent-1",
      target: "task-1",
      rel_type: "AGENT_COMPLETED_TASK",
      properties: {},
    },
  ],
};

const mockEmpty = { nodes: [], edges: [] };

test.describe("Brain Map page", () => {
  test("shows loading spinner during fetch", async ({ page }) => {
    await page.route("**/api/brain-map**", async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 2500));
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockGraph),
      });
    });

    await page.goto("/brain-map");
    await expect(page.locator(".page-state-loading")).toBeVisible();
    await expect(page.locator(".page-state-spinner")).toBeVisible();
  });

  test("shows error message on fetch failure", async ({ page }) => {
    await page.route("**/api/brain-map**", (route) => route.abort("failed"));
    await page.goto("/brain-map");
    await expect(page.locator(".page-state-error")).toBeVisible();
    await expect(page.locator(".page-state-title")).toContainText("Could not load");
  });

  test("shows empty state when graph has no nodes", async ({ page }) => {
    await page.route("**/api/brain-map**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEmpty),
      }),
    );
    await page.goto("/brain-map");
    await expect(page.locator(".page-state-empty")).toBeVisible();
    await expect(page.locator(".brain-map-svg")).toHaveCount(0);
  });

  test("renders populated graph and active nav link", async ({ page }) => {
    await page.route("**/api/brain-map**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockGraph),
      }),
    );
    await page.goto("/brain-map");
    await expect(page.locator(".brain-map-svg")).toBeVisible();
    await expect(page.locator(".brain-map-graph-node")).toHaveCount(2);
    await expect(page.locator('.nav-link.active[href="/brain-map"]')).toHaveCount(1);
  });

  test("opens node drawer on click", async ({ page }) => {
    await page.route("**/api/brain-map**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockGraph),
      }),
    );
    await page.goto("/brain-map");
    await page.locator(".brain-map-graph-node").nth(1).click();
    await expect(page.locator(".brain-map-drawer")).toContainText("task-1");
    await expect(page.locator(".brain-map-drawer")).toContainText("done");
  });
});
