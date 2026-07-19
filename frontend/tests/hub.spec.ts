import { expect, test, type Page } from "@playwright/test";

const mockSummary = {
  agent: {
    id: "a1",
    name: "SmokeMon",
    species_name: "Quadruped",
    level: 7,
    total_xp: 100,
    current_level_xp: 10,
    xp_to_next_level: 90,
    evolution_stage: "Trained",
    created_at: "2026-01-01T00:00:00Z",
  },
  birth_certificate: null,
  genome: { personality: {}, avatar_locked: {} },
  stats: { total_tasks: 0, total_skills: 0 },
  neighborhood: { nodes: [], edges: [] },
};

async function installHubMocks(page: Page) {
  await page.route("**/api/agent/summary", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(mockSummary) }),
  );
  await page.route("**/api/agent/living-state", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ current_form: { avatar_image_path: null }, risks_blockers: [] }),
    }),
  );
  await page.route("**/api/agent/brain-health", (route) =>
    route.fulfill({ status: 503, contentType: "application/json", body: '{"detail":"unavailable"}' }),
  );
  await page.route("**/api/tasks?limit=5&offset=0", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ tasks: [] }) }),
  );
  await page.route("**/api/**", (route) => {
    if (route.request().url().includes("/api/agent/summary")) return route.fallback();
    if (route.request().url().includes("/api/agent/living-state")) return route.fallback();
    if (route.request().url().includes("/api/agent/brain-health")) return route.fallback();
    if (route.request().url().includes("/api/tasks?limit=5&offset=0")) return route.fallback();
    return route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
  });
}

test("hub menu can open battle console", async ({ page }) => {
  await installHubMocks(page);
  await page.goto("/");
  await expect(page.getByTestId("home-page")).toBeVisible();
  await expect(page.getByTestId("hub-canvas")).toBeVisible();
  await expect(page.getByTestId("hub-game-menu")).toBeVisible();
  await page.getByTestId("home-link-battle-console").click();
  await expect(page).toHaveURL(/\/battle-console/);
});

test("hub canvas keyboard navigation opens a door route", async ({ page }) => {
  await installHubMocks(page);
  await page.goto("/");
  await expect(page.getByTestId("hub-canvas")).toBeVisible();

  const canvas = page.getByTestId("hub-canvas");
  await canvas.focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Enter");

  await expect(page).toHaveURL(/\/moves/);
});

test("hub menu can open an operator page", async ({ page }) => {
  await installHubMocks(page);
  await page.goto("/");
  await expect(page.getByTestId("hub-game-menu")).toBeVisible();
  await page.getByTestId("hub-menu-provider-lab").click();
  await expect(page).toHaveURL(/\/provider-lab/);
});
