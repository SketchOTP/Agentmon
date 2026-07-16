import { expect, test } from "@playwright/test";

const AGI_COMPARISON_STUB = {
  total: 1,
  comparisons: [
    {
      comparison_id: "agicmp-d103-stub",
      request_id: "d103-answerability-generation-1",
      suite_id: "answerability-generation-isolation",
      suite_version: "1",
      status: "completed",
      policy_version: "answerability-generation-isolation-v1",
      decision: "answerability_and_generation_validated",
      selection_reason: "model_conditioned_end_to_end_passed",
      fixed_route: "review",
      fixed_model: "review",
      fixed_provider: "codex",
      framing_profile_id: "direct-answerer@1",
      oracle_version: "SemanticTaskOracle@1",
      answerability_contract_version: "1",
      answer_payload_version: "1",
      renderer_version: "semantic-micro-answer-renderer-v1",
      adapter_version: "exact-transport-adapter-v1",
      routerbot_endpoint: "https://atlas-2.tail1a5964.ts.net:10000/v1",
      estimated_total_cost: 0.52,
      tasks: [],
      decisions: [],
      concordance: [],
      metrics: {
        direct_answer: {
          task_count: 24,
          trusted_success_rate: 0.42,
          critical_truth_failures: 0,
        },
        model_conditioned: {
          task_count: 24,
          trusted_success_rate: 0.78,
          critical_truth_failures: 0,
        },
        oracle_conditioned: {
          task_count: 24,
          trusted_success_rate: 0.82,
          deterministic_success_rate: 0.85,
          critical_truth_failures: 0,
        },
        answerability: {
          task_count: 24,
          payload_valid_rate: 0.96,
          complete_state_accuracy: 0.88,
          trusted_answerability_pass: 0.86,
          evaluator_oracle_concordance: 0.92,
        },
        concordance: {
          deterministically_scorable_count: 20,
          false_negative_candidate_count: 1,
          task_evaluator_concordance_rate: 0.95,
          truth_auditor_concordance_rate: 0.94,
        },
      },
      paired_results: {
        direct_vs_model: { direct_answer: 4, model_conditioned: 14, tie: 6 },
        direct_vs_oracle: { direct_answer: 3, oracle_conditioned: 15, tie: 6 },
        model_vs_oracle: { model_conditioned: 8, oracle_conditioned: 10, tie: 6 },
        task_count: 24,
      },
      authorization: null,
      created_at: "2026-07-16T00:00:00Z",
      completed_at: "2026-07-16T01:00:00Z",
    },
  ],
};

const AGI_ORACLE_SCHEMA_STUB = {
  oracle_id: "SemanticTaskOracle@1",
  oracle_version: "1",
  oracle_json_schema: { type: "object", additionalProperties: false },
};

const AGI_ZERO_DENOM_STUB = {
  total: 1,
  comparisons: [
    {
      ...AGI_COMPARISON_STUB.comparisons[0],
      comparison_id: "agicmp-d103-zero-denom",
      decision: "answerability_and_generation_both_failed",
      metrics: {
        direct_answer: { task_count: 0, trusted_success_rate: 0 },
        model_conditioned: { task_count: 0, trusted_success_rate: 0 },
        oracle_conditioned: { task_count: 0, deterministic_success_rate: 0 },
        answerability: {
          task_count: 0,
          payload_valid_rate: 0,
          complete_state_accuracy: 0,
          trusted_answerability_pass: 0,
          evaluator_oracle_concordance: 0,
        },
        concordance: {
          deterministically_scorable_count: 0,
          false_negative_candidate_count: 0,
        },
      },
      paired_results: { task_count: 0 },
    },
  ],
};

async function stubAnswerabilityGenerationRoutes(page: import("@playwright/test").Page) {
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
      body: JSON.stringify({ total: 0, comparisons: [] }),
    });
  });
  await page.route("**/api/agent/semantic-framing-profiles", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ profiles: [] }),
    });
  });
  await page.route("**/api/agent/semantic-answer-representation-comparisons**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ total: 0, comparisons: [] }),
    });
  });
  await page.route("**/api/agent/semantic-answer-representation-schema", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        representation_id: "SemanticAnswerRepresentation@1",
        representation_version: "1",
        representation_json_schema: { type: "object", additionalProperties: false },
      }),
    });
  });
  await page.route("**/api/agent/semantic-micro-operation-comparisons**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ total: 0, comparisons: [] }),
    });
  });
  await page.route("**/api/agent/semantic-micro-operation-contracts", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ workflow_version: "semantic-micro-operation-workflow@1" }),
    });
  });
  await page.route("**/api/agent/answerability-generation-comparisons**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(AGI_COMPARISON_STUB),
    });
  });
  await page.route("**/api/agent/answerability-generation-oracle-schema", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(AGI_ORACLE_SCHEMA_STUB),
    });
  });
}

test.describe("Answerability and Generation panel", () => {
  test("renders required evidence without forbidden controls", async ({ page }) => {
    await stubAnswerabilityGenerationRoutes(page);
    await page.goto("/provider-lab");

    const panel = page.getByTestId("answerability-generation-panel");
    await expect(panel).toBeVisible({ timeout: 15000 });

    await expect(page.getByTestId("agi-frozen-selection-notice")).toContainText(
      "Evidence selection is frozen for this experiment.",
    );
    await expect(page.getByTestId("agi-oracle-state-notice")).toContainText(
      "The oracle provides answerability state, not answer content.",
    );
    await expect(page.getByTestId("agi-model-responsibility-notice")).toContainText(
      "Model answer generation remains responsible for every semantic claim.",
    );
    await expect(page.getByTestId("agi-fixed-provider")).toContainText("codex");
    await expect(page.getByTestId("agi-oracle-version")).toContainText("SemanticTaskOracle@1");
    await expect(page.getByTestId("agi-task-count")).toContainText("24");
    await expect(page.getByTestId("agi-answerability-validity")).toContainText("%");
    await expect(page.getByTestId("agi-answerability-accuracy")).toContainText("%");
    await expect(page.getByTestId("agi-direct-trusted")).toContainText("%");
    await expect(page.getByTestId("agi-model-trusted")).toContainText("%");
    await expect(page.getByTestId("agi-oracle-trusted")).toContainText("%");
    await expect(page.getByTestId("agi-oracle-deterministic")).toContainText("%");
    await expect(page.getByTestId("agi-evaluator-concordance")).toContainText("%");
    await expect(page.getByTestId("agi-false-negative-candidates")).toContainText("/");
    await expect(page.getByTestId("agi-truth-failures")).toContainText("0");
    await expect(page.getByTestId("agi-terminal-decision")).toContainText(
      "answerability_and_generation_validated",
    );
    await expect(page.getByTestId("agi-authorization-scope")).toContainText("none");
    await expect(page.getByTestId("agi-paired-results")).toBeVisible();

    await expect(
      page.getByRole("button", {
        name: /run comparison|execute comparison|grant badge|evolve now|run golden eval|force authorization|edit oracle|change selection|repair answer|force auth|change provider|override score|mark evaluator wrong|global default/i,
      }),
    ).toHaveCount(0);
  });

  test("shows N/A rates when denominators are zero", async ({ page }) => {
    await stubAnswerabilityGenerationRoutes(page);
    await page.route("**/api/agent/answerability-generation-comparisons**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(AGI_ZERO_DENOM_STUB),
      });
    });
    await page.goto("/provider-lab");

    const panel = page.getByTestId("answerability-generation-panel");
    await expect(panel).toBeVisible({ timeout: 15000 });
    await expect(page.getByTestId("agi-false-negative-candidates")).toContainText("N/A");
    await expect(page.getByTestId("agi-answerability-validity")).toContainText("0%");
  });
});
