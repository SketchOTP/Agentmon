import { expect, test } from "@playwright/test";

const mockSummary = {
  agent: {
    id: "a1",
    name: "SmokeMon",
    species_name: "Quadruped",
    level: 7,
    total_xp: 1,
    current_level_xp: 1,
    xp_to_next_level: 1,
    evolution_stage: "Trained",
    created_at: "2026-01-01T00:00:00Z",
  },
  birth_certificate: null,
  genome: { personality: {}, avatar_locked: {} },
  stats: { total_tasks: 0, total_skills: 0 },
  neighborhood: { nodes: [], edges: [] },
};

const mockMoves = {
  agent_level: 7,
  slot_capacity: 6,
  skills: [],
  total: 0,
};

const mockEvolutionReadiness = {
  readiness_label: "developing",
  readiness_score: 0.1,
  current_stage: "Trained",
  candidate_next_stage: "Specialist",
  met_requirements: [] as string[],
  missing_requirements: ["More XP"],
  blocking_reasons: [] as string[],
  evidence_summary: { total_xp: 1, passed_tasks: 0 },
  missing_signals: [] as string[],
  inspection_note: "mock",
};

const mockLivingState = {
  identity: { agent_id: "a1", name: "SmokeMon", species_name: "Quadruped", evolution_stage: "Trained", created_at: "2026-01-01T00:00:00Z" },
  growth: { level: 7, total_xp: 1, current_level_xp: 1, xp_to_next_level: 1 },
  current_form: { evolution_stage: "Trained", avatar_image_path: null },
  recent_battles: [],
  recent_xp_events: [],
  move_growth: { counts: { proposed: 0, probation: 0, active: 0, mastered: 0, rejected: 0, candidate: 0 }, recent_proposed: [], recent_probation: [], recent_active: [], recent_mastered: [] },
  recent_learning_cycles: [],
  evolution_trail: [],
  avatar_events: [],
  risks_blockers: [],
  timeline: [],
  bounds: {},
  inspection_note: "mock",
};

const emptyListPayloads: Record<string, unknown> = {
  "/api/agent/brain-repair-proposals": { proposals: [], overall_status: "healthy", inspection_note: "mock" },
  "/api/agent/brain-dedupe-proposals": { proposals: [], overall_status: "none", inspection_note: "mock" },
  "/api/agent/dedupe-link-influence-readiness": { items: [], overall_status: "none", inspection_note: "mock" },
  "/api/agent/skill-archive-proposals": { proposals: [], overall_status: "none", inspection_note: "mock" },
  "/api/agent/skill-archive-outcome-reviews": { reviews: [], overall_status: "none", inspection_note: "mock" },
  "/api/agent/evolution-signal-integration-audit": {
    audit_id: "mock",
    overall_status: "watch",
    readiness_decision: "developing",
    signals: [],
    inspection_note: "mock",
  },
};

async function installBattleConsoleMocks(page: import("@playwright/test").Page) {
  await page.route("**/api/**", async (route) => {
    const url = route.request().url();

    if (url.includes("/api/agent/summary")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSummary),
      });
    }

    if (url.includes("/api/moves")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      });
    }

    if (url.includes("/api/agent/evolution-readiness")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      });
    }

    if (url.includes("/api/agent/living-state")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState),
      });
    }

    if (url.includes("/api/agent/brain-health")) {
      return route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ detail: "unavailable in smoke test" }),
      });
    }

    if (url.includes("/api/tasks")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ tasks: [], limit: 50, offset: 0, total: 0 }),
      });
    }

    for (const [path, payload] of Object.entries(emptyListPayloads)) {
      if (url.includes(path)) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(payload),
        });
      }
    }

    return route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
  });
}

test("battle console shows canvas scene and move panel testid", async ({ page }) => {
  await installBattleConsoleMocks(page);
  await page.goto("/battle-console");
  await expect(page.getByTestId("battle-scene-canvas")).toBeVisible();
  await expect(page.getByTestId("battle-move-panel")).toBeVisible();
  await expect(page.getByTestId("dialog-box")).toBeVisible();
});
