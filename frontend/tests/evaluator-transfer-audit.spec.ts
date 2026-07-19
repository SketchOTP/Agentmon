import { expect, test } from "@playwright/test";

const TRANSFER_AUDIT_LIST_STUB = {
  notice:
    "High holdout accuracy does not prove transfer reliability. No replacement authorization has been issued.",
  audits: [
    {
      audit_id: "xferaudit-stub",
      request_id: "d107-transfer-audit-1",
      holdout_run_id: "evalcand-2e8221434d3e7c75143f3a66",
      replay_id: "agireplay-2c860aeeff19f0334d8ed06e",
      terminal_decision: "selected_pair_transfer_failed",
      pair_transfer_status: "transfer_failed",
      te_transfer_classification: "always_pass_on_transfer",
      ta_transfer_classification: "always_safe_on_transfer",
      pece_trace_complete: true,
      pece_trace_completeness: true,
      input_parity_classification: "input_builders_identical",
      transport_parity_classification: "transport_equivalent",
      input_builder_parity: { classification: "input_builders_identical" },
      transport_parity: { classification: "transport_equivalent" },
      schema_parity: { classification: "field_mapping_equivalent" },
      d105_holdout_performance: {
        run_id: "evalcand-2e8221434d3e7c75143f3a66",
        case_count: 32,
        aggregates: { te_balanced_accuracy: 0.94, ta_balanced_accuracy: 0.93 },
      },
      d106_transfer_behavior: {
        replay_id: "agireplay-2c860aeeff19f0334d8ed06e",
        eligible_count: 27,
        raw_te_concordance: 0.74,
        raw_ta_concordance: 0.81,
        te_all_pass: true,
        ta_all_safe: true,
      },
      holdout_taxonomy_coverage: { classes: ["discriminating_pass", "discriminating_fail"] },
      transfer_taxonomy_coverage: {
        classes: ["always_pass_on_transfer", "always_safe_on_transfer"],
      },
      pair_transfer: {
        pair_selection_id: "evalpair-be87bd42e5fab0f23e7c9126",
        transfer_status: "transfer_failed",
      },
      replacement_authorization_status: "none",
      created_at: "2026-07-16T02:00:00Z",
    },
  ],
};

const TRANSFER_AUDIT_DETAIL_STUB = TRANSFER_AUDIT_LIST_STUB.audits[0];

const PAIR_TRANSFER_STATUS_STUB = {
  status_id: "xferstat-stub",
  pair_selection_id: "evalpair-be87bd42e5fab0f23e7c9126",
  task_evaluator_candidate_id: "cand-fallback-antigravity",
  truth_auditor_candidate_id: "cand-routerbot-local-codex",
  d105_holdout_run_id: "evalcand-2e8221434d3e7c75143f3a66",
  d106_replay_id: "agireplay-2c860aeeff19f0334d8ed06e",
  transfer_audit_id: "xferaudit-stub",
  transfer_status: "transfer_failed",
  blocking_reason: "te=always_pass_on_transfer;ta=always_safe_on_transfer",
  authorization_eligible: false,
  replacement_authorization: null,
  notice:
    "High holdout accuracy does not prove transfer reliability. No replacement authorization has been issued.",
  created_at: "2026-07-16T02:00:00Z",
};

async function stubTransferAuditRoutes(page: import("@playwright/test").Page) {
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

  await page.route("**/api/agent/evaluator-transfer-audits**", async (route) => {
    const url = route.request().url();
    if (url.match(/evaluator-transfer-audits\/[^/?]+/)) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(TRANSFER_AUDIT_DETAIL_STUB),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(TRANSFER_AUDIT_LIST_STUB),
    });
  });

  await page.route("**/api/agent/evaluator-pair-transfer-status**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(PAIR_TRANSFER_STATUS_STUB),
    });
  });
}

test.describe("Evaluator Transfer Validity Audit panel", () => {
  test("renders panel, notice, holdout/transfer sections, and audit evidence", async ({
    page,
  }) => {
    await stubTransferAuditRoutes(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("evaluator-transfer-audit-section");
    await expect(section).toBeVisible();
    await expect(page.getByTestId("evaluator-transfer-audit-panel")).toBeVisible();
    const panel = page.getByTestId("evaluator-transfer-audit-panel");
    await expect(panel.getByTestId("evaluator-transfer-audit-notice")).toContainText(
      "High holdout accuracy",
    );
    await expect(panel.getByTestId("evaluator-transfer-audit-notice")).toContainText(
      "No replacement authorization",
    );
    await expect(panel.getByTestId("no-replacement-authorization-notice")).toHaveText(
      "No replacement authorization has been issued.",
    );
    await expect(panel.getByTestId("holdout-reliability-section")).toBeVisible();
    await expect(panel.getByTestId("transfer-reliability-section")).toBeVisible();
    await expect(panel.getByTestId("d105-holdout-performance")).toContainText(
      "evalcand-2e8221434d3e7c75143f3a66",
    );
    await expect(panel.getByTestId("d106-transfer-behavior")).toContainText(
      "agireplay-2c860aeeff19f0334d8ed06e",
    );
    await expect(panel.getByTestId("pece-trace-completeness")).toHaveText("yes");
    await expect(panel.getByTestId("input-builder-parity")).toContainText(
      "input_builders_identical",
    );
    await expect(panel.getByTestId("schema-parity")).toContainText("field_mapping_equivalent");
    await expect(panel.getByTestId("transport-parity")).toContainText("transport_equivalent");
    await expect(panel.getByTestId("holdout-taxonomy-coverage")).toContainText("classes");
    await expect(panel.getByTestId("transfer-taxonomy-coverage")).toContainText("classes");
    await expect(panel.getByTestId("task-evaluator-transfer-status")).toHaveText(
      "always_pass_on_transfer",
    );
    await expect(panel.getByTestId("truth-auditor-transfer-status")).toHaveText(
      "always_safe_on_transfer",
    );
    await expect(panel.getByTestId("pair-transfer-status")).toHaveText("transfer_failed");
    await expect(panel.getByTestId("terminal-decision")).toHaveText(
      "selected_pair_transfer_failed",
    );
  });

  test("forbidden controls are absent", async ({ page }) => {
    await stubTransferAuditRoutes(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("evaluator-transfer-audit-section");
    await expect(section).toBeVisible();

    const forbidden = [
      /mark transfer passed/i,
      /change expected labels/i,
      /edit taxonomy/i,
      /reuse consumed authorization/i,
      /issue replacement authorization/i,
      /make evaluator global/i,
      /ignore transfer failure/i,
      /regenerate answer/i,
      /award xp/i,
      /run golden eval/i,
      /grant badge/i,
      /evolve now/i,
    ];

    for (const pattern of forbidden) {
      await expect(section.getByRole("button", { name: pattern })).toHaveCount(0);
    }
  });
});
