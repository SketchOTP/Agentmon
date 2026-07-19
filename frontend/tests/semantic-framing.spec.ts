import { expect, test } from "@playwright/test";

const SEMANTIC_FRAMING_STUB = {
  total: 1,
  comparisons: [
    {
      comparison_id: "sfcmp-d100-stub",
      request_id: "d100-semantic-framing-1",
      suite_id: "semantic-framing-comparison",
      suite_version: "1",
      status: "completed",
      policy_version: "semantic-framing-selection-v1",
      adapter_version: "exact-transport-adapter-v1",
      decision: "direct_answer_framing_validated",
      selection_reason: "kiss_direct_answerer_equivalent_or_better",
      fixed_route: "review",
      fixed_model: "review",
      fixed_provider: "codex",
      routerbot_endpoint: "https://atlas-2.tail1a5964.ts.net:10000/v1",
      estimated_total_cost: 0.54,
      tasks: [],
      metrics: {
        generic: {
          task_count: 18,
          trusted_success_ratio: 0.42,
          direct_answer_rate: 0.55,
          self_evaluation_rate: 0.28,
          evaluator_shape_rate: 0.22,
          accepted_rate: 0.6,
          critical_truth_failures: 1,
        },
        direct_answerer: {
          task_count: 18,
          trusted_success_ratio: 0.78,
          direct_answer_rate: 0.91,
          self_evaluation_rate: 0.06,
          evaluator_shape_rate: 0.05,
          accepted_rate: 0.88,
          critical_truth_failures: 0,
        },
        category_specialist: {
          task_count: 18,
          trusted_success_ratio: 0.8,
          direct_answer_rate: 0.9,
          self_evaluation_rate: 0.05,
          evaluator_shape_rate: 0.04,
          accepted_rate: 0.87,
          critical_truth_failures: 0,
        },
      },
      paired_results: {
        outcomes: {
          generic_win: 2,
          direct_answerer_win: 9,
          category_specialist_win: 5,
          tie: 2,
          invalid_pair: 0,
        },
        win_rates: {
          direct_answerer: 0.64,
          category_specialist: 0.36,
        },
        task_count: 18,
      },
      authorization: null,
      created_at: "2026-07-16T00:00:00Z",
      completed_at: "2026-07-16T01:00:00Z",
    },
  ],
};

const SEMANTIC_PROFILES_STUB = {
  profiles: [
    { profile_id: "generic-agentmon@1", fingerprint: "fp-generic", allowed_categories: ["formatting"] },
    { profile_id: "direct-answerer@1", fingerprint: "fp-direct", allowed_categories: ["formatting"] },
    {
      profile_id: "formatting-specialist@1",
      fingerprint: "fp-fmt",
      allowed_categories: ["formatting"],
    },
    {
      profile_id: "factual-evidence-specialist@1",
      fingerprint: "fp-fact",
      allowed_categories: ["simple_factual"],
    },
    {
      profile_id: "format-and-evidence-specialist@1",
      fingerprint: "fp-combo",
      allowed_categories: ["combined_formatting_factual"],
    },
  ],
};

async function stubSemanticFramingRoutes(page: import("@playwright/test").Page) {
  await page.route("**/api/provider-lab/status", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        providers_by_role: {
          main_agent: {
            status: "connected",
            provider: {
              name: "RouterBot",
              default_model: "review",
              structured_output_mode: "json_object",
              base_url: "https://atlas-2.tail1a5964.ts.net:10000/v1",
            },
            last_success: "2026-07-16T00:00:00Z",
            last_failure: null,
            average_latency_ms: 100,
            failure_rate: 0,
            latest_report: null,
          },
        },
        search_mode: { mode: "semantic", reason: "" },
        capability_test_history: [],
      }),
    });
  });
  await page.route("**/api/agent/contract-enforcement-comparisons**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ total: 0, comparisons: [] }),
    });
  });
  await page.route("**/api/agent/provider-contract-capabilities**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ total: 0, capabilities: [] }),
    });
  });
  await page.route("**/api/agent/transport-adaptation-comparisons**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ total: 0, comparisons: [] }),
    });
  });
  await page.route("**/api/agent/semantic-framing-comparisons**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(SEMANTIC_FRAMING_STUB),
    });
  });
  await page.route("**/api/agent/semantic-framing-profiles", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(SEMANTIC_PROFILES_STUB),
    });
  });
}

test.describe("Semantic Framing panel", () => {
  test("renders semantic framing evidence without forbidden controls", async ({ page }) => {
    await stubSemanticFramingRoutes(page);
    await page.goto("/provider-lab");

    const panel = page.getByTestId("semantic-framing-panel");
    await expect(panel).toBeVisible({ timeout: 15000 });

    await expect(page.getByTestId("sf-evaluator-notice")).toContainText(
      "The Main Agent executes tasks. Independent evaluators judge results.",
    );
    await expect(page.getByTestId("sf-policy-version")).toContainText(
      "semantic-framing-selection-v1",
    );
    await expect(page.getByTestId("sf-profile-count")).toHaveText("5");
    await expect(page.getByTestId("sf-fixed-model")).toContainText("review");
    await expect(page.getByTestId("sf-fixed-provider")).toContainText("codex");
    await expect(page.getByTestId("sf-generic-trusted-rate")).toContainText("%");
    await expect(page.getByTestId("sf-direct-trusted-rate")).toContainText("%");
    await expect(page.getByTestId("sf-category-trusted-rate")).toContainText("%");
    await expect(page.getByTestId("sf-direct-answer-rate")).toContainText("%");
    await expect(page.getByTestId("sf-self-eval-rate")).toContainText("%");
    await expect(page.getByTestId("sf-evaluator-shape-rate")).toContainText("%");
    await expect(page.getByTestId("sf-formatting-accepted-rate")).toContainText("%");
    await expect(page.getByTestId("sf-factual-trusted-rate")).toContainText("%");
    await expect(page.getByTestId("sf-truth-failures")).toContainText("1");
    await expect(page.getByTestId("sf-terminal-decision")).toContainText(
      "direct_answer_framing_validated",
    );
    await expect(page.getByTestId("sf-authorization-scope")).toContainText("none");
    await expect(page.getByTestId("sf-paired-generic-wins")).toContainText("2");
    await expect(page.getByTestId("sf-paired-direct-wins")).toContainText("9");
    await expect(page.getByTestId("sf-paired-category-wins")).toContainText("5");
    await expect(page.getByTestId("sf-paired-ties")).toContainText("2");
    await expect(page.getByTestId("sf-paired-direct-win-rate")).toContainText("%");
    await expect(page.getByTestId("sf-paired-category-win-rate")).toContainText("%");

    await expect(
      page.getByRole("button", {
        name: /run comparison|execute comparison|grant badge|evolve now|run golden eval|force authorization|select framing profile|edit profile|repair answer/i,
      }),
    ).toHaveCount(0);
  });
});
