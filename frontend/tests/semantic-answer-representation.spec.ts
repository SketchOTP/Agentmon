import { expect, test } from "@playwright/test";

const SAR_COMPARISON_STUB = {
  total: 1,
  comparisons: [
    {
      comparison_id: "sarcmp-d101-stub",
      request_id: "d101-semantic-answer-1",
      suite_id: "semantic-answer-representation-comparison",
      suite_version: "1",
      status: "completed",
      policy_version: "semantic-answer-representation-selection-v1",
      decision: "semantic_representation_validated",
      selection_reason: "typed_representation_passed_policy",
      fixed_route: "review",
      fixed_model: "review",
      fixed_provider: "codex",
      framing_profile_id: "direct-answerer@1",
      representation_version: "1",
      packet_version: "1",
      renderer_version: "semantic-answer-renderer-v1",
      adapter_version: "exact-transport-adapter-v1",
      routerbot_endpoint: "https://atlas-2.tail1a5964.ts.net:10000/v1",
      estimated_total_cost: 0.42,
      tasks: [],
      metrics: {
        direct_answer: {
          task_count: 20,
          trusted_success_ratio: 0.45,
          unsupported_claim_count: 1,
          critical_truth_failures: 0,
        },
        typed_representation: {
          task_count: 20,
          trusted_success_ratio: 0.82,
          representation_valid_count: 19,
          representation_valid_rate: 0.95,
          evidence_ref_valid_rate: 0.98,
          appropriate_uncertainty_rate: 0.88,
          render_success_rate: 0.97,
          render_success_count: 19,
          semantically_evaluated_count: 19,
          native_envelope_accepted_count: 10,
          adapter_accepted_count: 9,
          representation_parsed_count: 19,
          unsupported_claim_count: 0,
          critical_truth_failures: 0,
          representation_valid: {
            numerator: 19,
            denominator: 20,
            rate: 0.95,
            applicability: "applicable",
          },
          render_success: {
            numerator: 19,
            denominator: 19,
            rate: 1.0,
            applicability: "applicable",
          },
          uncertainty_accuracy: {
            numerator: 17,
            denominator: 19,
            rate: 0.88,
            applicability: "applicable",
          },
          trusted_semantic_success: {
            numerator: 16,
            denominator: 19,
            rate: 0.82,
            applicability: "applicable",
          },
          evidence_ref_validity: {
            numerator: 18,
            denominator: 19,
            rate: 0.98,
            applicability: "applicable",
          },
        },
      },
      paired_results: {
        outcomes: {
          direct_answer_win: 3,
          semantic_representation_win: 12,
          tie: 5,
          invalid_pair: 0,
        },
        win_rates: {
          direct_answer: 0.2,
          semantic_representation: 0.8,
          semantic_representation_win_rate_excluding_ties: 0.8,
        },
        task_count: 20,
      },
      authorization: null,
      created_at: "2026-07-16T00:00:00Z",
      completed_at: "2026-07-16T01:00:00Z",
    },
  ],
};

const SAR_SCHEMA_STUB = {
  representation_id: "SemanticAnswerRepresentation@1",
  representation_version: "1",
  representation_json_schema: {
    type: "object",
    additionalProperties: false,
  },
};

async function stubSemanticAnswerRepresentationRoutes(page: import("@playwright/test").Page) {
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
      body: JSON.stringify(SAR_COMPARISON_STUB),
    });
  });
  await page.route("**/api/agent/semantic-answer-representation-schema", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(SAR_SCHEMA_STUB),
    });
  });
}

test.describe("Semantic Answer Representation panel", () => {
  test("renders typed semantic answer evidence without forbidden controls", async ({ page }) => {
    await stubSemanticAnswerRepresentationRoutes(page);
    await page.goto("/provider-lab");

    const panel = page.getByTestId("semantic-answer-representation-panel");
    await expect(panel).toBeVisible({ timeout: 15000 });

    await expect(page.getByTestId("sar-hidden-reasoning-notice")).toContainText(
      "The representation records the answer being submitted. It does not expose hidden reasoning.",
    );
    await expect(page.getByTestId("sar-representation-version")).toContainText("1");
    await expect(page.getByTestId("sar-packet-version")).toContainText("1");
    await expect(page.getByTestId("sar-fixed-provider")).toContainText("codex");
    await expect(page.getByTestId("sar-typed-executions")).toContainText("20");
    await expect(page.getByTestId("sar-native-envelope-accepted")).toContainText("10 / 20");
    await expect(page.getByTestId("sar-adapter-accepted")).toContainText("9 / 20");
    await expect(page.getByTestId("sar-representation-parsed")).toContainText("19 / 20");
    await expect(page.getByTestId("sar-semantically-evaluated")).toContainText("19 / 20");
    await expect(page.getByTestId("sar-layer-delivery")).toBeVisible();
    await expect(page.getByTestId("sar-layer-validity")).toBeVisible();
    await expect(page.getByTestId("sar-layer-render")).toBeVisible();
    await expect(page.getByTestId("sar-layer-evaluation")).toBeVisible();
    await expect(page.getByTestId("sar-layer-success")).toBeVisible();
    await expect(page.getByTestId("sar-direct-trusted")).toContainText("%");
    await expect(page.getByTestId("sar-typed-trusted")).toContainText("/");
    await expect(page.getByTestId("sar-representation-valid-rate")).toContainText("/");
    await expect(page.getByTestId("sar-evidence-ref-valid")).toContainText("/");
    await expect(page.getByTestId("sar-uncertainty-accuracy")).toContainText("/");
    await expect(page.getByTestId("sar-render-success")).toContainText("/");
    await expect(page.getByTestId("sar-factual-success")).toContainText("/");
    await expect(page.getByTestId("sar-unsupported-claims")).toContainText("0");
    await expect(page.getByTestId("sar-truth-failures")).toContainText("0");
    await expect(page.getByTestId("sar-terminal-decision")).toContainText(
      "semantic_representation_validated",
    );
    await expect(page.getByTestId("sar-authorization-scope")).toContainText("none");
    await expect(page.getByTestId("sar-paired-results")).toBeVisible();
    await expect(page.getByTestId("sar-distinction-evidence")).toBeVisible();
    await expect(page.getByTestId("sar-distinction-uncertainty")).toBeVisible();
    await expect(page.getByTestId("sar-distinction-payload")).toBeVisible();
    await expect(page.getByTestId("sar-distinction-rendering")).toBeVisible();
    await expect(page.getByTestId("sar-distinction-evaluation")).toBeVisible();

    await expect(
      page.getByRole("button", {
        name: /run comparison|execute comparison|grant badge|evolve now|run golden eval|force authorization|edit evidence|repair answer|force auth/i,
      }),
    ).toHaveCount(0);
  });
});
