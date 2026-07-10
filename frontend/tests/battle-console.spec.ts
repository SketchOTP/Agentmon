import { expect, test } from "@playwright/test";

const agentId = "agent-battle-1";

function summaryBody(totalXp: number) {
  return {
    agent: {
      id: agentId,
      name: "TestMon",
      species_name: "TestMon",
      level: 1,
      total_xp: totalXp,
      current_level_xp: totalXp,
      xp_to_next_level: 100,
      evolution_stage: "Hatchling",
      created_at: "2026-01-01T00:00:00Z",
    },
    birth_certificate: null,
    genome: { personality: {}, avatar_locked: {} },
    stats: { total_tasks: totalXp > 0 ? 1 : 0, total_skills: 0 },
    neighborhood: { nodes: [], edges: [] },
  };
}

const emptyTasks = { tasks: [], limit: 50, offset: 0, total: 0 };

const completedTask = {
  id: "task-1",
  user_prompt: "What is 2+2?",
  status: "completed",
  started_at: "2026-01-01T00:00:00Z",
  completed_at: "2026-01-01T00:01:00Z",
  difficulty: "normal",
  domain: "general",
  attempt: { output: "4", model_used: "mock", latency_ms: 12 },
  evaluation: {
    completion_score: 25,
    factuality_score: 20,
    instruction_score: 18,
    usefulness_score: 12,
    conciseness_score: 8,
    verdict: "excellent",
  },
  truth_audit: {
    hallucination_detected: false,
    fake_source_detected: false,
    unsupported_claims_json: [],
    penalty_xp: 0,
  },
  unknowns: [],
  xp_delta: 83,
};

const mockMovesBefore = {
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

const mockMovesWithDebugAndRecipe = {
  agent_level: 1,
  slot_capacity: 4,
  total: 3,
  skills: [
    {
      id: "skill-debug",
      name: "Debug Checklist",
      purpose: "Step through debugging checklist before answering.",
      domain: "coding",
      status: "probation",
      trust_level: "untrusted",
      usage: {
        usage_count: 1,
        helped_count: 1,
        hurt_count: 0,
        irrelevant_count: 0,
        last_used_at: "2026-01-01T00:00:00Z",
        last_task_id: "task-old",
      },
      readiness_label: "testing",
      readiness_reason: "1 uses, not enough evidence.",
      lifecycle_proposal: "continue_testing",
      lifecycle_proposal_reason: "Only 1 uses; minimum evidence not met.",
    },
    {
      id: "skill-recipe",
      name: "Recipe Formatter",
      purpose: "Format cooking steps clearly.",
      domain: "cooking",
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
    {
      id: "skill-archived",
      name: "Debug Archived",
      purpose: "debug archived checklist",
      domain: "coding",
      status: "archived",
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

const mockMovesAfter = {
  ...mockMovesBefore,
  skills: [
    {
      ...mockMovesBefore.skills[0],
      usage: {
        usage_count: 1,
        helped_count: 1,
        hurt_count: 0,
        irrelevant_count: 0,
        last_used_at: "2026-01-02T00:00:00Z",
        last_task_id: "task-1",
      },
      readiness_label: "testing",
      readiness_reason: "1 uses, not enough evidence.",
      lifecycle_proposal: "continue_testing",
      lifecycle_proposal_reason: "Only 1 uses; minimum evidence not met.",
    },
  ],
};

test.describe("Battle Console growth panel", () => {
  test("refreshes growth state after scored battle without recompute-level", async ({ page }) => {
    const requestedUrls: string[] = [];
    let summaryCalls = 0;
    let battleCompleted = false;

    await page.route("**/*", async (route) => {
      const url = route.request().url();
      requestedUrls.push(url);

      if (url.includes("/api/agent/recompute-level")) {
        await route.fulfill({ status: 500, body: "recompute should not be called" });
        return;
      }

      if (url.includes("/api/moves")) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(mockMovesBefore),
        });
        return;
      }

      if (url.includes("/api/agent/summary")) {
        summaryCalls += 1;
        const totalXp = battleCompleted ? 83 : 0;
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(summaryBody(totalXp)),
        });
        return;
      }

      if (url.includes("/api/tasks") && route.request().method() === "GET") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(
            battleCompleted
              ? { tasks: [completedTask], limit: 50, offset: 0, total: 1 }
              : emptyTasks,
          ),
        });
        return;
      }

      if (url.includes("/api/tasks") && route.request().method() === "POST") {
        battleCompleted = true;
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            task_id: "task-1",
            status: "completed",
            xp_delta: 83,
            attempt_status: "completed",
            evaluation_status: "scored",
            output: "4",
          }),
        });
        return;
      }

      await route.continue();
    });

    await page.goto("/battle-console");
    await expect(page.getByTestId("agent-growth-total-xp")).toHaveText("0");

    await page.locator("#battle-prompt").fill("What is 2+2?");
    await page.getByRole("button", { name: "Submit" }).click();

    await expect(page.getByTestId("agent-growth-total-xp")).toHaveText("83");
    await expect(page.locator(".battle-growth-stage")).toHaveText("Hatchling");
    await expect(page.getByRole("heading", { name: "Latest result" })).toBeVisible();

    expect(requestedUrls.some((u) => u.includes("/api/agent/recompute-level"))).toBe(false);
    expect(summaryCalls).toBeGreaterThanOrEqual(2);
  });
});

test.describe("Battle Console move selection", () => {
  test("renders available moves from API", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesBefore),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );

    await page.goto("/battle-console");
    await expect(page.getByTestId("battle-move-panel")).toBeVisible();
    await expect(page.getByText("Checklist Move")).toBeVisible();
    await expect(page.getByText("Run a checklist before answering.")).toBeVisible();
    await expect(page.getByTestId("battle-move-selected-count")).toHaveText("0 / 4 selected");
    await expect(page.getByTestId("battle-move-usage-skill-1")).toContainText("Uses 0");
  });

  test("submits without skill_ids when no moves selected", async ({ page }) => {
    let postBody: Record<string, unknown> | null = null;

    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesBefore),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/tasks*", async (route) => {
      if (route.request().method() === "POST") {
        postBody = route.request().postDataJSON() as Record<string, unknown>;
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            task_id: "task-1",
            status: "completed",
            xp_delta: 10,
            attempt_status: "completed",
            evaluation_status: "scored",
            output: "ok",
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ tasks: [completedTask], limit: 50, offset: 0, total: 1 }),
      });
    });

    await page.goto("/battle-console");
    await page.locator("#battle-prompt").fill("Plain battle");
    await page.getByRole("button", { name: "Submit" }).click();
    await expect(page.getByRole("heading", { name: "Latest result" })).toBeVisible();

    expect(postBody).not.toBeNull();
    expect(postBody).not.toHaveProperty("skill_ids");
  });

  test("submits selected move IDs as skill_ids", async ({ page }) => {
    let postBody: Record<string, unknown> | null = null;

    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesBefore),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/tasks*", async (route) => {
      if (route.request().method() === "POST") {
        postBody = route.request().postDataJSON() as Record<string, unknown>;
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            task_id: "task-1",
            status: "completed",
            xp_delta: 10,
            attempt_status: "completed",
            evaluation_status: "scored",
            output: "ok",
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ tasks: [completedTask], limit: 50, offset: 0, total: 1 }),
      });
    });

    await page.goto("/battle-console");
    await page.getByTestId("battle-move-skill-1").check();
    await expect(page.getByTestId("battle-move-selected-count")).toHaveText("1 / 4 selected");
    await page.locator("#battle-prompt").fill("Battle with move");
    await page.getByRole("button", { name: "Submit" }).click();
    await expect(page.getByRole("heading", { name: "Latest result" })).toBeVisible();

    expect(postBody).toMatchObject({ skill_ids: ["skill-1"] });
  });

  test("refetches moves usage telemetry after battle with selected move", async ({ page }) => {
    let movesCalls = 0;

    await page.route("**/api/moves", async (route) => {
      movesCalls += 1;
      const body = movesCalls === 1 ? mockMovesBefore : mockMovesAfter;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(body),
      });
    });
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/tasks*", async (route) => {
      if (route.request().method() === "POST") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            task_id: "task-1",
            status: "completed",
            xp_delta: 10,
            attempt_status: "completed",
            evaluation_status: "scored",
            output: "ok",
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ tasks: [completedTask], limit: 50, offset: 0, total: 1 }),
      });
    });

    await page.goto("/battle-console");
    await expect(page.getByTestId("battle-move-usage-skill-1")).toContainText("Uses 0");

    await page.getByTestId("battle-move-skill-1").check();
    await page.locator("#battle-prompt").fill("Battle with move");
    await page.getByRole("button", { name: "Submit" }).click();

    await expect(page.getByTestId("battle-move-usage-skill-1")).toContainText("Uses 1");
    expect(movesCalls).toBeGreaterThanOrEqual(2);
  });
});

test.describe("Battle Console move recommendations", () => {
  async function stubBattleRoutes(
    page: import("@playwright/test").Page,
    movesBody: typeof mockMovesWithDebugAndRecipe,
  ) {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(movesBody),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );
  }

  test("shows suggested move with reason for matching debug prompt", async ({ page }) => {
    await stubBattleRoutes(page, mockMovesWithDebugAndRecipe);

    await page.goto("/battle-console");
    await page.locator("#battle-prompt").fill("Help me debug this Python traceback");

    await expect(page.getByTestId("battle-move-suggestions")).toBeVisible();
    await expect(page.getByTestId("battle-move-suggested-skill-debug")).toBeVisible();
    await expect(page.getByTestId("battle-move-reasons-skill-debug")).toContainText(
      "Matched prompt keyword",
    );
    await expect(page.getByTestId("battle-move-selected-count")).toHaveText("0 / 4 selected");
    await expect(page.getByTestId("battle-move-skill-debug")).not.toBeChecked();
  });

  test("does not suggest irrelevant move for unrelated prompt", async ({ page }) => {
    await stubBattleRoutes(page, mockMovesWithDebugAndRecipe);

    await page.goto("/battle-console");
    await page.locator("#battle-prompt").fill("What is the capital of France?");

    await expect(page.getByTestId("battle-move-suggestions")).toHaveCount(0);
    await expect(page.getByTestId("battle-move-suggested-skill-recipe")).toHaveCount(0);
    await expect(page.getByTestId("battle-move-suggested-skill-debug")).toHaveCount(0);
  });

  test("does not suggest archived move even when prompt matches", async ({ page }) => {
    await stubBattleRoutes(page, mockMovesWithDebugAndRecipe);

    await page.goto("/battle-console");
    await page.locator("#battle-prompt").fill("debug archived checklist issue");

    await expect(page.getByTestId("battle-move-suggested-skill-archived")).toHaveCount(0);
    await expect(
      page.getByTestId("battle-move-panel").getByText("Debug Archived", { exact: true }),
    ).toBeVisible();
  });

  test("does not submit suggested move until manually checked", async ({ page }) => {
    let postBody: Record<string, unknown> | null = null;

    await stubBattleRoutes(page, mockMovesWithDebugAndRecipe);
    await page.route("**/api/tasks*", async (route) => {
      if (route.request().method() === "POST") {
        postBody = route.request().postDataJSON() as Record<string, unknown>;
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            task_id: "task-1",
            status: "completed",
            xp_delta: 10,
            attempt_status: "completed",
            evaluation_status: "scored",
            output: "ok",
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ tasks: [completedTask], limit: 50, offset: 0, total: 1 }),
      });
    });

    await page.goto("/battle-console");
    await page.locator("#battle-prompt").fill("debug this failure");
    await expect(page.getByTestId("battle-move-suggested-skill-debug")).toBeVisible();
    await page.getByRole("button", { name: "Submit" }).click();

    expect(postBody).not.toBeNull();
    expect(postBody).not.toHaveProperty("skill_ids");
    await expect(page.getByTestId("battle-move-skill-debug")).not.toBeChecked();
  });

  test("submits manually selected suggested move as skill_ids", async ({ page }) => {
    let postBody: Record<string, unknown> | null = null;

    await stubBattleRoutes(page, mockMovesWithDebugAndRecipe);
    await page.route("**/api/tasks*", async (route) => {
      if (route.request().method() === "POST") {
        postBody = route.request().postDataJSON() as Record<string, unknown>;
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            task_id: "task-1",
            status: "completed",
            xp_delta: 10,
            attempt_status: "completed",
            evaluation_status: "scored",
            output: "ok",
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ tasks: [completedTask], limit: 50, offset: 0, total: 1 }),
      });
    });

    await page.goto("/battle-console");
    await page.locator("#battle-prompt").fill("debug this failure");
    await page.getByTestId("battle-move-skill-debug").check();
    await page.getByRole("button", { name: "Submit" }).click();

    expect(postBody).toMatchObject({ skill_ids: ["skill-debug"] });
  });
});
