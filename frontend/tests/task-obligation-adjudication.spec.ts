import { expect, test } from "@playwright/test";

const OBLIGATION_LIST_STUB = {
  notice:
    "Task-obligation evaluation and transfer validation do not change the global evaluator configuration.",
  promotion_status: "promotion_not_authorized",
  selections: [
    {
      selection_id: "toae-stub",
      request_id: "d111-selection-1",
      screen_id: "task-evaluator-candidate-screen@1",
      screen_fingerprint: "b9bf4c53e9725cb1deadbeef",
      challenge_id: "evaluator-transfer-challenge@1",
      challenge_fingerprint: "f20ad5744310f44524630c66e77566d07ac9a0fa544a1e6b1cad54a686bb1754",
      holdout_id: "evaluator-transfer-holdout@1",
      holdout_fingerprint: "7d2b9bcdf69b9695f796a81f06da0ab394c8d12e79c80bf9187e782a13fbbf42",
      architecture_version: "task-obligation-adjudicator-v1",
      obligation_compiler_version: "task-obligation-compiler-v1",
      atomic_protocol_version: "atomic-semantic-prompt-v1+atomic-exact-token-parser-v1",
      deterministic_gate_version: "deterministic-task-evaluation@1",
      aggregation_policy_version: "task-obligation-aggregation-v1",
      d110_diagnosis: {
        diagnosis_id: "d111-d110-semantic-failure-diagnosis",
        shared_pipeline_defect: false,
        historical_evidence_immutable: true,
        primary_classification_counts: { invalid_enum: 27 },
        architectural_pattern: "schema_contract_overcomplex",
      },
      compiler_fixture_status: {
        _all_passed: { ok: true, passed_count: 12, fixture_count: 12 },
      },
      atomic_fixture_status: {
        _all_passed: { ok: true, passed_count: 13, fixture_count: 13 },
      },
      semantic_candidates: [
        {
          candidate_id: "task-obligation-adjudicator-v1-cursor",
          requested_route_or_model: "cheap",
          resolved_provider: "cursor",
          obligation_variant: "task-obligation-adjudicator-v1+cursor",
        },
        {
          candidate_id: "task-obligation-adjudicator-v1-claude",
          requested_route_or_model: "research",
          resolved_provider: "claude",
          obligation_variant: "task-obligation-adjudicator-v1+claude",
        },
      ],
      screen_metrics: {
        candidate_count: 3,
        qualified_count: 2,
        ranked: [
          {
            metrics: {
              trusted_result_count: 12,
              balanced_accuracy: 0.92,
              atomic_protocol_compliance_rate: 1.0,
              semantic_obligation_count: 24,
            },
          },
        ],
      },
      challenge_metrics: {
        candidate_count: 2,
        qualified_count: 1,
        ranked: [
          {
            metrics: {
              trusted_result_count: 8,
              balanced_accuracy: 0.9,
              atomic_protocol_compliance_rate: 1.0,
            },
          },
        ],
      },
      selected_candidate: {
        candidate_id: "task-obligation-adjudicator-v1-cursor",
        requested_route_or_model: "cheap",
        resolved_provider: "cursor",
        obligation_variant: "task-obligation-adjudicator-v1+cursor",
      },
      incumbent_ta: {
        candidate_id: "cand-routerbot-local-codex",
        requested_route_or_model: "routerbot-local",
        resolved_provider: "codex",
      },
      authorization_id: "toaeauth-stub",
      claim_id: "toaeclaim-stub",
      holdout_run_id: "toaehold-stub",
      te_holdout_metrics: {
        trusted_result_count: 6,
        balanced_accuracy: 0.88,
        atomic_protocol_compliance_rate: 1.0,
      },
      ta_holdout_metrics: {
        trusted_result_count: 6,
        balanced_accuracy: 0.87,
        atomic_protocol_compliance_rate: 1.0,
      },
      selection_decision: "task_obligation_candidate_selected",
      terminal_decision: "pair_transfer_validated_pending_promotion",
      pair_status: "pair_transfer_validated",
      promotion_status: "promotion_not_authorized",
      evidence: { authorization_state: "consumed", objective_obligation_count: 18, semantic_obligation_count: 24 },
      created_at: "2026-07-17T12:00:00Z",
      completed_at: "2026-07-17T12:05:00Z",
    },
  ],
};

async function stubObligationRoutes(page: import("@playwright/test").Page) {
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

  await page.route("**/api/agent/task-obligation-evaluator-selections**", async (route) => {
    const url = route.request().url();
    if (url.match(/task-obligation-evaluator-selections\/[^/?]+/)) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(OBLIGATION_LIST_STUB.selections[0]),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(OBLIGATION_LIST_STUB),
    });
  });
}

test.describe("Task Obligation Adjudication panel", () => {
  test("renders panel, diagnosis, compiler, atomic protocol, metrics, promotion-not-authorized", async ({
    page,
  }) => {
    await stubObligationRoutes(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("task-obligation-adjudication-section");
    await expect(section).toBeVisible();
    await expect(page.getByTestId("task-obligation-adjudication-panel")).toBeVisible();
    const panel = page.getByTestId("task-obligation-adjudication-panel");
    await expect(
      panel
        .getByTestId("global-evaluator-unchanged-notice"),
    ).toHaveText(
      "Task-obligation evaluation and transfer validation do not change the global evaluator configuration.",
    );
    await expect(panel.getByTestId("d110-failure-diagnosis")).toContainText(
      "schema_contract_overcomplex",
    );
    await expect(panel.getByTestId("d110-failure-diagnosis")).toContainText("shared pipeline defect: no");
    await expect(panel.getByTestId("obligation-compiler-version")).toContainText(
      "task-obligation-compiler-v1",
    );
    await expect(panel.getByTestId("obligation-counts")).toContainText("semantic");
    await expect(panel.getByTestId("atomic-protocol-status")).toContainText("yes");
    await expect(panel.getByTestId("semantic-candidates")).toContainText(
      "task-obligation-adjudicator-v1-cursor",
    );
    await expect(panel.getByTestId("atomic-compliance-rates")).toContainText("1");
    await expect(panel.getByTestId("screen-metrics")).toContainText("trusted 12");
    await expect(panel.getByTestId("challenge-metrics")).toContainText("trusted 8");
    await expect(panel.getByTestId("selected-candidate")).toContainText(
      "task-obligation-adjudicator-v1-cursor",
    );
    await expect(panel.getByTestId("te-holdout-metrics")).toContainText("trusted 6");
    await expect(panel.getByTestId("ta-holdout-metrics")).toContainText("trusted 6");
    await expect(panel.getByTestId("authorization-status")).toHaveText("consumed");
    await expect(panel.getByTestId("promotion-status")).toHaveText("promotion_not_authorized");
  });

  test("forbidden controls are absent from panel HTML", async ({ page }) => {
    await stubObligationRoutes(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("task-obligation-adjudication-section");
    await expect(section).toBeVisible();

    const panelHtml = await page.getByTestId("task-obligation-adjudication-panel").innerHTML();
    const forbidden = [
      /edit obligation/i,
      /promote evaluator/i,
      /promote/i,
      /select candidate/i,
      /mark selected/i,
      /make evaluator global/i,
      /award xp/i,
      /evolve now/i,
      /run golden eval/i,
      /grant badge/i,
      /edit evaluator/i,
      /override/i,
    ];

    for (const pattern of forbidden) {
      await expect(section.getByRole("button", { name: pattern })).toHaveCount(0);
      expect(panelHtml).not.toMatch(pattern);
    }
  });
});
