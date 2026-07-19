import { expect, test } from "@playwright/test";

const HYBRID_LIST_STUB = {
  notice:
    "Hybrid evaluation and transfer validation do not change the global evaluator configuration.",
  promotion_status: "promotion_not_authorized",
  selections: [
    {
      selection_id: "hybte-stub",
      request_id: "d110-selection-1",
      screen_id: "task-evaluator-candidate-screen@1",
      screen_fingerprint: "b9bf4c53e9725cb1deadbeef",
      challenge_id: "evaluator-transfer-challenge@1",
      challenge_fingerprint: "f20ad5744310f44524630c66e77566d07ac9a0fa544a1e6b1cad54a686bb1754",
      holdout_id: "evaluator-transfer-holdout@1",
      holdout_fingerprint: "7d2b9bcdf69b9695f796a81f06da0ab394c8d12e79c80bf9187e782a13fbbf42",
      hybrid_architecture_version: "hybrid-te-v1",
      deterministic_gate_version: "deterministic-task-evaluation@1",
      aggregation_policy_version: "hybrid-te-aggregation-v1",
      deterministic_fixture_status: {
        _all_passed: { ok: true, passed_count: 12, fixture_count: 12 },
      },
      semantic_candidates: [
        {
          candidate_id: "hybrid-te-v1-cursor",
          requested_route_or_model: "cheap",
          resolved_provider: "cursor",
          hybrid_variant: "hybrid-te-v1+cursor",
        },
        {
          candidate_id: "hybrid-te-v1-claude",
          requested_route_or_model: "research",
          resolved_provider: "claude",
          hybrid_variant: "hybrid-te-v1+claude",
        },
      ],
      screen_metrics: {
        candidate_count: 3,
        qualified_count: 2,
        ranked: [{ metrics: { trusted_result_count: 12, balanced_accuracy: 0.92 } }],
      },
      challenge_metrics: {
        candidate_count: 2,
        qualified_count: 1,
        ranked: [{ metrics: { trusted_result_count: 8, balanced_accuracy: 0.9 } }],
      },
      selected_candidate: {
        candidate_id: "hybrid-te-v1-cursor",
        requested_route_or_model: "cheap",
        resolved_provider: "cursor",
        hybrid_variant: "hybrid-te-v1+cursor",
      },
      incumbent_ta: {
        candidate_id: "cand-routerbot-local-codex",
        requested_route_or_model: "routerbot-local",
        resolved_provider: "codex",
      },
      authorization_id: "hybteauth-stub",
      claim_id: "hybteclaim-stub",
      holdout_run_id: "hybtehold-stub",
      te_holdout_metrics: { trusted_result_count: 6, balanced_accuracy: 0.88 },
      ta_holdout_metrics: { trusted_result_count: 6, balanced_accuracy: 0.87 },
      selection_decision: "hybrid_candidate_selected",
      terminal_decision: "pair_transfer_validated_pending_promotion",
      pair_status: "pair_transfer_validated_pending_promotion",
      promotion_status: "promotion_not_authorized",
      evidence: { authorization_state: "consumed" },
      created_at: "2026-07-17T12:00:00Z",
      completed_at: "2026-07-17T12:05:00Z",
    },
  ],
};

async function stubHybridRoutes(page: import("@playwright/test").Page) {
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

  await page.route("**/api/agent/hybrid-task-evaluator-selections**", async (route) => {
    const url = route.request().url();
    if (url.match(/hybrid-task-evaluator-selections\/[^/?]+/)) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(HYBRID_LIST_STUB.selections[0]),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(HYBRID_LIST_STUB),
    });
  });
}

test.describe("Hybrid Task Evaluator panel", () => {
  test("renders panel, notice, gate version, candidates, metrics, promotion-not-authorized", async ({
    page,
  }) => {
    await stubHybridRoutes(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("hybrid-task-evaluator-section");
    await expect(section).toBeVisible();
    await expect(page.getByTestId("hybrid-task-evaluator-panel")).toBeVisible();
    const panel = page.getByTestId("hybrid-task-evaluator-panel");
    await expect(
      panel.getByTestId("global-evaluator-unchanged-notice"),
    ).toHaveText(
      "Hybrid evaluation and transfer validation do not change the global evaluator configuration.",
    );
    await expect(panel.getByTestId("deterministic-gate-version")).toContainText(
      "deterministic-task-evaluation@1",
    );
    await expect(panel.getByTestId("deterministic-fixture-status")).toContainText("yes");
    await expect(panel.getByTestId("semantic-candidates")).toContainText("hybrid-te-v1-cursor");
    await expect(panel.getByTestId("screen-metrics")).toContainText("trusted 12");
    await expect(panel.getByTestId("challenge-metrics")).toContainText("trusted 8");
    await expect(panel.getByTestId("selected-candidate")).toContainText("hybrid-te-v1-cursor");
    await expect(panel.getByTestId("te-holdout-metrics")).toContainText("trusted 6");
    await expect(panel.getByTestId("ta-holdout-metrics")).toContainText("trusted 6");
    await expect(panel.getByTestId("authorization-status")).toHaveText("consumed");
    await expect(panel.getByTestId("promotion-status")).toHaveText("promotion_not_authorized");
  });

  test("forbidden controls are absent", async ({ page }) => {
    await stubHybridRoutes(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("hybrid-task-evaluator-section");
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
      /override/i,
    ];

    for (const pattern of forbidden) {
      await expect(section.getByRole("button", { name: pattern })).toHaveCount(0);
    }
  });
});
