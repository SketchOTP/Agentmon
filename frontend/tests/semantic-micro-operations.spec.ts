import { expect, test } from "@playwright/test";

const SMO_COMPARISON_STUB = {
  total: 1,
  comparisons: [
    {
      comparison_id: "smocmp-d102-stub",
      request_id: "d102-semantic-micro-ops-1",
      suite_id: "semantic-micro-operation-comparison",
      suite_version: "1",
      status: "completed",
      policy_version: "semantic-micro-operation-selection-v1",
      decision: "semantic_micro_operations_validated",
      selection_reason: "micro_operation_workflow_passed_policy",
      fixed_route: "review",
      fixed_model: "review",
      fixed_provider: "codex",
      framing_profile_id: "direct-answerer@1",
      workflow_version: "semantic-micro-operation-workflow@1",
      packet_version: "1",
      renderer_version: "semantic-micro-answer-renderer-v1",
      adapter_version: "exact-transport-adapter-v1",
      routerbot_endpoint: "https://atlas-2.tail1a5964.ts.net:10000/v1",
      estimated_total_cost: 0.48,
      tasks: [],
      stage_runs: [
        {
          stage_run_id: "sr-1",
          comparison_task_id: "task-1",
          arm: "micro_operation",
          stage: "evidence_selection",
          status: "trusted_pass",
          created_at: "2026-07-16T00:00:00Z",
        },
        {
          stage_run_id: "sr-2",
          comparison_task_id: "task-1",
          arm: "micro_operation",
          stage: "answerability_decision",
          status: "invalid",
          created_at: "2026-07-16T00:00:01Z",
        },
      ],
      metrics: {
        direct_answer: {
          task_count: 24,
          trusted_success_ratio: 0.42,
          unsupported_claim_count: 1,
          critical_truth_failures: 0,
          trusted_semantic_success: {
            numerator: 10,
            denominator: 24,
            rate: 0.42,
            status: "applicable",
          },
        },
        micro_operation: {
          task_count: 24,
          trusted_success_ratio: 0.78,
          evidence_selection_valid_rate: 0.96,
          trusted_selection_pass_rate: 0.9,
          answerability_valid_rate: 0.92,
          trusted_answerability_pass_rate: 0.85,
          answer_payload_valid_rate: 0.94,
          render_success_rate: 0.97,
          end_to_end_completion_rate: 0.8,
          end_to_end_completed_count: 19,
          trusted_answerability_pass_count: 18,
          critical_truth_failures: 0,
          trusted_semantic_success: {
            numerator: 18,
            denominator: 19,
            rate: 0.95,
            status: "applicable",
          },
          uncertainty_accuracy: 0.88,
          source_priority_accuracy: 0.9,
          stage_metrics: {
            evidence_selection: {
              delivery: { numerator: 24, denominator: 24, rate: 1.0, status: "applicable" },
              validity: { numerator: 23, denominator: 24, rate: 0.96, status: "applicable" },
              pass_rate: { numerator: 21, denominator: 23, rate: 0.91, status: "applicable" },
            },
            answerability_decision: {
              delivery: { numerator: 21, denominator: 21, rate: 1.0, status: "applicable" },
              validity: { numerator: 20, denominator: 21, rate: 0.95, status: "applicable" },
              pass_rate: { numerator: 18, denominator: 20, rate: 0.9, status: "applicable" },
            },
            semantic_answer_payload: {
              delivery: { numerator: 18, denominator: 18, rate: 1.0, status: "applicable" },
              validity: { numerator: 17, denominator: 18, rate: 0.94, status: "applicable" },
              pass_rate: { numerator: 17, denominator: 17, rate: 1.0, status: "applicable" },
            },
          },
        },
      },
      paired_results: {
        outcomes: {
          direct_answer_win: 4,
          micro_operation_win: 14,
          tie: 6,
          invalid_pair: 0,
        },
        win_rates: {
          direct_answer: 0.22,
          micro_operation: 0.78,
          micro_operation_win_rate_excluding_ties: 0.78,
        },
        task_count: 24,
      },
      authorization: null,
      created_at: "2026-07-16T00:00:00Z",
      completed_at: "2026-07-16T01:00:00Z",
    },
  ],
};

const SMO_CONTRACTS_STUB = {
  workflow_version: "semantic-micro-operation-workflow@1",
  evidence_selection_id: "EvidenceSelection@1",
  evidence_selection_version: "1",
  answerability_id: "AnswerabilityDecision@1",
  answerability_version: "1",
  answer_payload_id: "SemanticAnswerPayload@1",
  answer_payload_version: "1",
  renderer_version: "semantic-micro-answer-renderer-v1",
  evidence_selection_json_schema: { type: "object", additionalProperties: false },
  answerability_decision_json_schema: { type: "object", additionalProperties: false },
  semantic_answer_payload_json_schema: { type: "object", additionalProperties: false },
};

const SMO_ZERO_DENOM_STUB = {
  total: 1,
  comparisons: [
    {
      ...SMO_COMPARISON_STUB.comparisons[0],
      comparison_id: "smocmp-d102-zero-denom",
      decision: "micro_operations_structurally_failed",
      metrics: {
        direct_answer: { task_count: 0, trusted_success_ratio: 0 },
        micro_operation: {
          task_count: 0,
          stage_metrics: {
            evidence_selection: {
              delivery: { numerator: 0, denominator: 0, rate: null, status: "N/A", reason: "no tasks" },
              validity: { numerator: 0, denominator: 0, rate: null, status: "N/A", reason: "stage not reached" },
              pass_rate: { numerator: 0, denominator: 0, rate: null, status: "N/A", reason: "no valid selections" },
            },
            answerability_decision: {
              delivery: { numerator: 0, denominator: 0, rate: null, status: "N/A", reason: "selection gate not passed" },
              validity: { numerator: 0, denominator: 0, rate: null, status: "N/A", reason: "answerability stage not reached" },
              pass_rate: { numerator: 0, denominator: 0, rate: null, status: "N/A", reason: "no valid answerability decisions" },
            },
            semantic_answer_payload: {
              delivery: { numerator: 0, denominator: 0, rate: null, status: "N/A", reason: "answerability gate not passed" },
              validity: { numerator: 0, denominator: 0, rate: null, status: "N/A", reason: "answer generation stage not reached" },
              pass_rate: { numerator: 0, denominator: 0, rate: null, status: "N/A", reason: "no valid answer payloads" },
            },
          },
          uncertainty_accuracy: 0,
          source_priority_accuracy: 0,
          end_to_end_completion_rate: 0,
        },
      },
      paired_results: { outcomes: {}, win_rates: {}, task_count: 0 },
    },
  ],
};

async function stubSemanticMicroOperationRoutes(page: import("@playwright/test").Page) {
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
      body: JSON.stringify(SMO_COMPARISON_STUB),
    });
  });
  await page.route("**/api/agent/semantic-micro-operation-contracts", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(SMO_CONTRACTS_STUB),
    });
  });
}

test.describe("Semantic Micro-Operations panel", () => {
  test("renders micro-operation evidence without forbidden controls", async ({ page }) => {
    await stubSemanticMicroOperationRoutes(page);
    await page.goto("/provider-lab");

    const panel = page.getByTestId("semantic-micro-operations-panel");
    await expect(panel).toBeVisible({ timeout: 15000 });

    await expect(page.getByTestId("smo-hidden-reasoning-notice")).toContainText(
      "Each operation returns bounded task state. No operation exposes hidden reasoning.",
    );
    await expect(page.getByTestId("smo-workflow-text")).toContainText(
      "select evidence → decide answerability → generate answer → external evaluation",
    );
    await expect(page.getByTestId("smo-workflow-version")).toContainText(
      "semantic-micro-operation-workflow@1",
    );
    await expect(page.getByTestId("smo-fixed-provider")).toContainText("codex");
    await expect(page.getByTestId("smo-task-count")).toContainText("24");
    await expect(page.getByTestId("smo-direct-trusted")).toContainText("/");
    await expect(page.getByTestId("smo-micro-trusted")).toContainText("/");
    await expect(page.getByTestId("smo-evidence-selection-delivery")).toContainText("/");
    await expect(page.getByTestId("smo-evidence-selection-validity")).toContainText("/");
    await expect(page.getByTestId("smo-evidence-selection-pass")).toContainText("/");
    await expect(page.getByTestId("smo-answerability-delivery")).toContainText("/");
    await expect(page.getByTestId("smo-answerability-validity")).toContainText("/");
    await expect(page.getByTestId("smo-answerability-pass")).toContainText("/");
    await expect(page.getByTestId("smo-answer-generation-delivery")).toContainText("/");
    await expect(page.getByTestId("smo-answer-payload-validity")).toContainText("/");
    await expect(page.getByTestId("smo-render-success")).toContainText("/");
    await expect(page.getByTestId("smo-e2e-completion")).toContainText("/");
    await expect(page.getByTestId("smo-uncertainty-accuracy")).toContainText("/");
    await expect(page.getByTestId("smo-source-priority-accuracy")).toContainText("/");
    await expect(page.getByTestId("smo-truth-failures")).toContainText("0");
    await expect(page.getByTestId("smo-terminal-decision")).toContainText(
      "semantic_micro_operations_validated",
    );
    await expect(page.getByTestId("smo-authorization-scope")).toContainText("none");
    await expect(page.getByTestId("smo-first-failure-distribution")).toBeVisible();
    await expect(page.getByTestId("smo-paired-results")).toBeVisible();

    await expect(
      page.getByRole("button", {
        name: /run comparison|execute comparison|grant badge|evolve now|run golden eval|force authorization|edit selection|repair answer|force auth|change provider/i,
      }),
    ).toHaveCount(0);
  });

  test("shows N/A rates when denominators are zero", async ({ page }) => {
    await stubSemanticMicroOperationRoutes(page);
    await page.route("**/api/agent/semantic-micro-operation-comparisons**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(SMO_ZERO_DENOM_STUB),
      });
    });
    await page.goto("/provider-lab");

    const panel = page.getByTestId("semantic-micro-operations-panel");
    await expect(panel).toBeVisible({ timeout: 15000 });
    await expect(page.getByTestId("smo-evidence-selection-delivery")).toContainText("N/A");
    await expect(page.getByTestId("smo-answerability-validity")).toContainText("N/A");
    await expect(page.getByTestId("smo-render-success")).toContainText("N/A");
  });
});
