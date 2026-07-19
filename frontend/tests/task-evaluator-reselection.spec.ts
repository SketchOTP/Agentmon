import { expect, test } from "@playwright/test";

const RESELECTION_LIST_STUB = {
  notice:
    "Candidate selection and transfer validation do not change the global evaluator configuration.",
  selections: [
    {
      selection_id: "teresel-stub",
      request_id: "d109-reselection-1",
      screen_id: "task-evaluator-candidate-screen@1",
      screen_fingerprint: "b9bf4c53e9725cb1deadbeef",
      challenge_id: "evaluator-transfer-challenge@1",
      challenge_fingerprint: "f20ad5744310f44524630c66e77566d07ac9a0fa544a1e6b1cad54a686bb1754",
      holdout_id: "evaluator-transfer-holdout@1",
      holdout_fingerprint: "7d2b9bcdf69b9695f796a81f06da0ab394c8d12e79c80bf9187e782a13fbbf42",
      discovery: {
        candidates: [
          {
            candidate_id: "cand-fallback-antigravity",
            requested_route_or_model: "fallback",
            resolved_provider: "antigravity",
            eligibility: "same_as_failed_candidate",
            eligible_for_screen: false,
          },
          {
            candidate_id: "cand-review-openai",
            requested_route_or_model: "review",
            resolved_provider: "openai",
            eligibility: "eligible",
            eligible_for_screen: true,
          },
        ],
        eligible_for_screen: [
          {
            candidate_id: "cand-review-openai",
            requested_route_or_model: "review",
            resolved_provider: "openai",
            eligibility: "eligible",
          },
        ],
        eligible_count: 1,
        discovered_count: 2,
      },
      screen_metrics: {
        candidate_count: 1,
        qualified_count: 1,
        ranked: [{ metrics: { trusted_result_count: 12, balanced_accuracy: 0.92 } }],
      },
      challenge_metrics: {
        candidate_count: 1,
        qualified_count: 1,
        ranked: [{ metrics: { trusted_result_count: 8, balanced_accuracy: 0.9 } }],
      },
      selected_candidate: {
        candidate_id: "cand-review-openai",
        requested_route_or_model: "review",
        resolved_provider: "openai",
        eligibility: "eligible",
      },
      incumbent_ta: {
        candidate_id: "cand-routerbot-local-codex",
        requested_route_or_model: "routerbot-local",
        resolved_provider: "codex",
      },
      authorization_id: "tereselauth-stub",
      claim_id: "tereselclaim-stub",
      holdout_run_id: "tereselhold-stub",
      te_holdout_metrics: { trusted_result_count: 6, balanced_accuracy: 0.88 },
      ta_holdout_metrics: { trusted_result_count: 6, balanced_accuracy: 0.87 },
      selection_decision: "selected",
      terminal_decision: "pair_transfer_validated_pending_promotion",
      pair_status: "pair_transfer_validated_pending_promotion",
      promotion_status: "promotion_not_authorized",
      pipeline_ok: true,
      holdout_run: true,
      evidence: { authorization_state: "consumed" },
      created_at: "2026-07-17T12:00:00Z",
      completed_at: "2026-07-17T12:05:00Z",
    },
  ],
};

async function stubReselectionRoutes(page: import("@playwright/test").Page) {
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

  await page.route("**/api/agent/task-evaluator-reselections**", async (route) => {
    const url = route.request().url();
    if (url.match(/task-evaluator-reselections\/[^/?]+/)) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(RESELECTION_LIST_STUB.selections[0]),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(RESELECTION_LIST_STUB),
    });
  });
}

test.describe("Task Evaluator Reselection panel", () => {
  test("renders panel, notice, and required evidence testids", async ({ page }) => {
    await stubReselectionRoutes(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("task-evaluator-reselection-section");
    await expect(section).toBeVisible();
    await expect(page.getByTestId("task-evaluator-reselection-panel")).toBeVisible();
    const panel = page.getByTestId("task-evaluator-reselection-panel");
    await expect(
      panel
        .getByTestId("global-evaluator-unchanged-notice"),
    ).toHaveText(
      "Candidate selection and transfer validation do not change the global evaluator configuration.",
    );
    await expect(panel.getByTestId("failed-incumbent-te")).toContainText(
      "cand-fallback-antigravity",
    );
    await expect(panel.getByTestId("failed-incumbent-te")).toContainText("fallback/antigravity");
    await expect(panel.getByTestId("candidate-identities")).toContainText("cand-review-openai");
    await expect(panel.getByTestId("candidate-eligibility")).toContainText("eligible");
    await expect(panel.getByTestId("screen-metrics")).toContainText("trusted 12");
    await expect(panel.getByTestId("challenge-metrics")).toContainText("trusted 8");
    await expect(panel.getByTestId("selected-candidate")).toContainText("cand-review-openai");
    await expect(panel.getByTestId("incumbent-truth-auditor")).toContainText(
      "cand-routerbot-local-codex",
    );
    await expect(panel.getByTestId("te-holdout-metrics")).toContainText("trusted 6");
    await expect(panel.getByTestId("ta-holdout-metrics")).toContainText("trusted 6");
    await expect(panel.getByTestId("authorization-status")).toHaveText("consumed");
    await expect(panel.getByTestId("pair-transfer-decision")).toHaveText(
      "pair_transfer_validated_pending_promotion",
    );
    await expect(panel.getByTestId("promotion-status")).toHaveText("promotion_not_authorized");
  });

  test("forbidden controls are absent", async ({ page }) => {
    await stubReselectionRoutes(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("task-evaluator-reselection-section");
    await expect(section).toBeVisible();

    const forbidden = [
      /promote/i,
      /select candidate/i,
      /mark selected/i,
      /make evaluator global/i,
      /award xp/i,
      /evolve now/i,
      /run golden eval/i,
      /grant badge/i,
      /edit evaluator/i,
    ];

    for (const pattern of forbidden) {
      await expect(section.getByRole("button", { name: pattern })).toHaveCount(0);
    }
  });
});
