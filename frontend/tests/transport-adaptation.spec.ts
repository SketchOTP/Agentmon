import { expect, test } from "@playwright/test";

const TRANSPORT_STUB = {
  total: 1,
  comparisons: [
    {
      comparison_id: "tacmp-d099-stub",
      request_id: "d099-exact-transport-adapter-1",
      suite_id: "transport-adaptation-comparison",
      suite_version: "1",
      status: "completed",
      policy_version: "exact-transport-adapter-selection-v1",
      adapter_version: "exact-transport-adapter-v1",
      decision: "transport_improved_semantics_failed",
      selection_reason: "trusted_success_ratio",
      original_recorded_decision: "adapter_no_improvement",
      corrected_audited_decision: "transport_improved_semantics_failed",
      correction_reason:
        "calculation_bug_fixed_then_recomputed: adapted arm structural_success_count omitted accepted rows",
      correction_timestamp: "2026-07-15T23:11:28.546228+00:00",
      routerbot_endpoint: "https://atlas-2.tail1a5964.ts.net:10000/v1",
      estimated_total_cost: 0.15,
      models: [
        {
          model_id: "ta-review",
          route: "review",
          role: "baseline",
          capability_summary_json: "{}",
        },
      ],
      tasks: [],
      metrics: {
        native: {
          native_envelope_valid_rate: 0.0,
          structural_success_rate: 0.5,
        },
        adapted: {
          native_envelope_valid_rate: 0.0,
          adaptable_count: 10,
          adapted_envelope_valid_rate: 0.92,
          task_payload_valid_rate: 0.9,
          trusted_success_ratio: 0.45,
          critical_truth_failures: 2,
          fields_added: 0,
          fields_removed: 0,
          values_changed: 0,
          rejection_classes: { markdown_fence: 1, evaluator_shape: 1 },
        },
      },
      authorization: null,
      created_at: "2026-07-15T00:00:00Z",
      completed_at: "2026-07-15T01:00:00Z",
    },
  ],
};

async function stubTransportRoutes(page: import("@playwright/test").Page) {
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
            last_success: "2026-07-15T00:00:00Z",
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
      body: JSON.stringify(TRANSPORT_STUB),
    });
  });
}

test.describe("Transport Adaptation panel", () => {
  test("renders exact transport adapter evidence without forbidden controls", async ({ page }) => {
    await stubTransportRoutes(page);
    await page.goto("/provider-lab");

    const panel = page.getByTestId("transport-adaptation-panel");
    await expect(panel).toBeVisible({ timeout: 15000 });

    await expect(page.getByTestId("ta-adapter-version")).toContainText("exact-transport-adapter-v1");
    await expect(page.getByTestId("ta-native-envelope-rate")).toContainText("%");
    await expect(page.getByTestId("ta-adaptable-count")).toContainText("10");
    await expect(page.getByTestId("ta-adapted-envelope-rate")).toContainText("%");
    await expect(page.getByTestId("ta-schema-valid-rate")).toContainText("%");
    await expect(page.getByTestId("ta-semantic-success")).toContainText("%");
    await expect(page.getByTestId("ta-truth-failures")).toContainText("2");
    await expect(page.getByTestId("ta-fields-added")).toHaveText("0");
    await expect(page.getByTestId("ta-fields-removed")).toHaveText("0");
    await expect(page.getByTestId("ta-values-changed")).toHaveText("0");
    await expect(page.getByTestId("ta-terminal-decision")).toContainText(
      "transport_improved_semantics_failed",
    );
    await expect(page.getByTestId("ta-original-decision")).toContainText("adapter_no_improvement");
    await expect(page.getByTestId("ta-corrected-decision")).toContainText(
      "transport_improved_semantics_failed",
    );
    await expect(page.getByTestId("ta-correction-reason")).toContainText(
      "calculation_bug_fixed_then_recomputed",
    );
    await expect(page.getByTestId("ta-correction-timestamp")).toContainText("2026-07-15");
    await expect(page.getByTestId("ta-authorization-scope")).toContainText("none");
    await expect(page.getByTestId("ta-no-repair-notice")).toContainText("does not repair answers");
    await expect(page.getByTestId("ta-legend-raw")).toBeVisible();
    await expect(page.getByTestId("ta-legend-adapted")).toBeVisible();
    await expect(page.getByTestId("ta-legend-projected")).toBeVisible();
    await expect(page.getByTestId("ta-legend-correctness")).toBeVisible();
    await expect(page.getByTestId("ta-rejection-markdown_fence")).toBeVisible();

    await expect(
      page.getByRole("button", {
        name: /repair answer|remove extra prose|add missing field|rename key|coerce type|select hidden answer|mark adaptable|force authorization|run golden eval|grant badge|evolve now/i,
      }),
    ).toHaveCount(0);
  });
});
