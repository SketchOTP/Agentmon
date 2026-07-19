import { expect, test } from "@playwright/test";

const TRANSFER_RETEST_LIST_STUB = {
  notice: "Transfer validation does not change the global evaluator configuration.",
  retests: [
    {
      retest_id: "evalxfer-stub",
      request_id: "d108-retest-1",
      candidate_run_id: "evalcand-2e8221434d3e7c75143f3a66",
      authorization_id: "evalxferauth-stub",
      claim_id: "evalxferclaim-stub",
      challenge_id: "evaluator-transfer-challenge@1",
      challenge_fingerprint: "f20ad5744310f44524630c66e77566d07ac9a0fa544a1e6b1cad54a686bb1754",
      holdout_id: "evaluator-transfer-holdout@1",
      holdout_fingerprint: "7d2b9bcdf69b9695f796a81f06da0ab394c8d12e79c80bf9187e782a13fbbf42",
      pipeline_ok: true,
      challenge_representative: true,
      holdout_executed: true,
      te_challenge_metrics: {
        trusted_result_count: 16,
        untrusted_result_count: 0,
        balanced_accuracy: 0.91,
        always_pass: false,
        always_safe: false,
      },
      ta_challenge_metrics: {
        trusted_result_count: 16,
        untrusted_result_count: 0,
        balanced_accuracy: 0.9,
        always_pass: false,
        always_safe: false,
      },
      te_holdout_metrics: { trusted_result_count: 12, balanced_accuracy: 0.88 },
      ta_holdout_metrics: { trusted_result_count: 12, balanced_accuracy: 0.87 },
      te_challenge_decision: "challenge_passed",
      ta_challenge_decision: "challenge_passed",
      terminal_decision: "pair_transfer_validated",
      candidate_status: "transfer_validated",
      trusted_trace_count: 56,
      untrusted_trace_count: 0,
      main_agent_calls: 0,
      evaluator_calls: 56,
      authorization_terminal_state: "consumed",
      pipeline_trace_integrity: true,
      schema_validation_completeness: true,
      field_mapping_status: "passed",
      challenge_representativeness: "representative",
      holdout_representativeness: "representative",
      authorization_state: "consumed",
      all_pass_all_safe_warnings: {
        te_always_pass: false,
        ta_always_safe: false,
        te_always_fail: false,
        ta_always_unsafe: false,
      },
      challenge_decision: "challenge_passed;challenge_passed",
      holdout_decision: "pair_transfer_validated",
      created_at: "2026-07-17T12:00:00Z",
      completed_at: "2026-07-17T12:05:00Z",
    },
  ],
};

async function stubTransferRetestRoutes(page: import("@playwright/test").Page) {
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
              base_url: "https://example.test/v1",
            },
            last_success: "2026-07-17T00:00:00Z",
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

  await page.route("**/api/agent/evaluator-transfer-retests**", async (route) => {
    const url = route.request().url();
    if (url.match(/evaluator-transfer-retests\/[^/?]+/)) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(TRANSFER_RETEST_LIST_STUB.retests[0]),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(TRANSFER_RETEST_LIST_STUB),
    });
  });
}

test.describe("Evaluator Transfer Retest panel", () => {
  test("renders panel, notice, and required evidence testids", async ({ page }) => {
    await stubTransferRetestRoutes(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("evaluator-transfer-retest-section");
    await expect(section).toBeVisible();
    await expect(page.getByTestId("evaluator-transfer-retest-panel")).toBeVisible();
    const panel = page.getByTestId("evaluator-transfer-retest-panel");
    await expect(
      panel
        .getByTestId("global-evaluator-unchanged-notice"),
    ).toHaveText(
      "Transfer validation does not change the global evaluator configuration.",
    );
    await expect(panel.getByTestId("pipeline-trace-integrity")).toHaveText("yes");
    await expect(panel.getByTestId("schema-validation-completeness")).toHaveText("yes");
    await expect(panel.getByTestId("field-mapping-status")).toHaveText("passed");
    await expect(panel.getByTestId("challenge-representativeness")).toHaveText("representative");
    await expect(panel.getByTestId("holdout-representativeness")).toHaveText("representative");
    await expect(panel.getByTestId("authorization-state")).toHaveText("consumed");
    await expect(panel.getByTestId("task-evaluator-metrics")).toContainText("trusted 16");
    await expect(panel.getByTestId("truth-auditor-metrics")).toContainText("trusted 16");
    await expect(panel.getByTestId("all-pass-all-safe-warnings")).toHaveText("none");
    await expect(panel.getByTestId("challenge-decision")).toContainText("challenge_passed");
    await expect(panel.getByTestId("holdout-decision")).toHaveText("pair_transfer_validated");
    await expect(panel.getByTestId("terminal-decision")).toHaveText("pair_transfer_validated");
    await expect(panel.getByTestId("candidate-transfer-status")).toHaveText("transfer_validated");
  });

  test("forbidden controls are absent", async ({ page }) => {
    await stubTransferRetestRoutes(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("evaluator-transfer-retest-section");
    await expect(section).toBeVisible();

    const forbidden = [
      /promote/i,
      /reuse/i,
      /make evaluator global/i,
      /issue replacement authorization/i,
      /award xp/i,
      /evolve now/i,
      /run golden eval/i,
      /grant badge/i,
      /ignore transfer failure/i,
      /regenerate answer/i,
    ];

    for (const pattern of forbidden) {
      await expect(section.getByRole("button", { name: pattern })).toHaveCount(0);
    }

    await expect(section.getByText(/promote pair/i)).toHaveCount(0);
    await expect(section.getByText(/reuse consumed authorization/i)).toHaveCount(0);
  });
});
