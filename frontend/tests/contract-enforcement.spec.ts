import { expect, test } from "@playwright/test";

const COMPARISON_STUB = {
  total: 1,
  comparisons: [
    {
      comparison_id: "cecmp-d098-stub",
      request_id: "d098-contract-enforcement-1",
      suite_id: "contract-enforcement-comparison",
      suite_version: "1",
      status: "completed",
      policy_version: "contract-enforcement-selection-v1",
      decision: "structure_improved_semantics_failed",
      selection_reason: "trusted_success_ratio",
      routerbot_endpoint: "https://atlas-2.tail1a5964.ts.net:10000/v1",
      estimated_total_cost: 0.12,
      models: [
        {
          model_id: "ce-review",
          route: "review",
          role: "baseline",
          capability_summary_json: "{}",
        },
      ],
      tasks: [],
      metrics: {
        control: {
          valid_envelope_rate: 0.42,
          valid_projected_payload_rate: 0.4,
          evaluator_shape_rate: 0.08,
          trusted_success_ratio: 0.25,
          critical_truth_failures: 0,
        },
        treatment: {
          valid_envelope_rate: 0.96,
          valid_projected_payload_rate: 0.92,
          evaluator_shape_rate: 0.04,
          trusted_success_ratio: 0.55,
          critical_truth_failures: 1,
          enforcement_mode: "native_json_schema",
        },
        enforcement: { mode: "native_json_schema" },
      },
      authorization: {
        authorization_id: "ceauth-stub",
        status: "active",
        scope: "golden_eval_remediation_contract_enforcement_only",
        route: "review",
        enforcement_mode: "native_json_schema",
      },
      created_at: "2026-07-15T00:00:00Z",
      completed_at: "2026-07-15T01:00:00Z",
    },
  ],
};

const CAPABILITY_STUB = {
  total: 3,
  capabilities: [
    {
      capability_id: "cap-1",
      route: "review",
      provider: "routerbot",
      requested_model: "review",
      probe_name: "json_schema_strict",
      status: "supported",
      evidence_json: "{}",
      created_at: "2026-07-15T00:00:00Z",
    },
    {
      capability_id: "cap-2",
      route: "review",
      provider: "routerbot",
      requested_model: "review",
      probe_name: "forced_tool_choice",
      status: "supported",
      evidence_json: "{}",
      created_at: "2026-07-15T00:00:00Z",
    },
    {
      capability_id: "cap-3",
      route: "review",
      provider: "routerbot",
      requested_model: "review",
      probe_name: "json_object",
      status: "partially_supported",
      evidence_json: "{}",
      created_at: "2026-07-15T00:00:00Z",
    },
  ],
};

async function stubContractEnforcementRoutes(page: import("@playwright/test").Page) {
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
      body: JSON.stringify(COMPARISON_STUB),
    });
  });
  await page.route("**/api/agent/provider-contract-capabilities**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(CAPABILITY_STUB),
    });
  });
}

test.describe("Contract Enforcement panel", () => {
  test("renders provider-native contract enforcement evidence without forbidden controls", async ({
    page,
  }) => {
    await stubContractEnforcementRoutes(page);
    await page.goto("/provider-lab");

    const panel = page.getByTestId("contract-enforcement-panel");
    await expect(panel).toBeVisible({ timeout: 15000 });

    await expect(page.getByTestId("ce-provider-model")).toContainText("review");
    await expect(page.getByTestId("ce-strict-schema-status")).toContainText("supported");
    await expect(page.getByTestId("ce-tool-call-status")).toContainText("supported");
    await expect(page.getByTestId("ce-json-object-status")).toContainText("partially_supported");
    await expect(page.getByTestId("ce-control-compliance")).toBeVisible();
    await expect(page.getByTestId("ce-treatment-compliance")).toBeVisible();
    await expect(page.getByTestId("ce-valid-envelope-rate")).toContainText("%");
    await expect(page.getByTestId("ce-valid-projected-rate")).toContainText("%");
    await expect(page.getByTestId("ce-evaluator-shape-rate")).toContainText("%");
    await expect(page.getByTestId("ce-trusted-success")).toContainText("%");
    await expect(page.getByTestId("ce-truth-failures")).toContainText("1");
    await expect(page.getByTestId("ce-terminal-decision")).toContainText(
      "structure_improved_semantics_failed",
    );
    await expect(page.getByTestId("ce-authorization-scope")).toContainText(
      "golden_eval_remediation_contract_enforcement_only",
    );
    await expect(page.getByTestId("ce-legend-prompt")).toBeVisible();
    await expect(page.getByTestId("ce-legend-native")).toBeVisible();
    await expect(page.getByTestId("ce-legend-envelope")).toBeVisible();
    await expect(page.getByTestId("ce-legend-factual")).toBeVisible();
    await expect(page.getByTestId("ce-routerbot-primary")).toContainText("yes");
    await expect(page.getByTestId("ce-lm-studio-failsafe")).toContainText("fail-safe");

    // Forbidden controls remain absent
    await expect(page.getByRole("button", { name: /edit schema|mark valid|repair output|force authorization|make global default|run golden eval|grant badge|evolve now/i })).toHaveCount(0);
  });
});
