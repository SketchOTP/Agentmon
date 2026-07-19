import { expect, test } from "@playwright/test";

const REPLAY_LIST_STUB = {
  notice: "Existing Main Agent answers were re-evaluated. No answer was regenerated or repaired.",
  replays: [
    {
      replay_id: "agireplay-stub",
      source_comparison_id: "agicmp-5dca6bf7ecf3a44879d5845cda27",
      authorization_id: "evalcauth-230e9694855d26e3af5d6b26",
      authorization_claim_id: "evalclaim-stub",
      authorization_status: "consumed",
      task_evaluator_identity: {
        candidate_id: "cand-fallback-antigravity",
        requested_route_or_model: "fallback",
        concrete_resolved_model: "fallback",
        resolved_provider: "antigravity",
      },
      truth_auditor_identity: {
        candidate_id: "cand-routerbot-local-codex",
        requested_route_or_model: "routerbot-local",
        concrete_resolved_model: "routerbot-local",
        resolved_provider: "codex",
      },
      eligible_answer_count: 27,
      excluded_answer_count: 45,
      model_conditioned: {
        eligible: 14,
        trusted_semantic_success: 5,
        deterministic_success: 10,
        te_valid: 14,
        ta_valid: 14,
        both_pece_trusted: 14,
      },
      oracle_conditioned: {
        eligible: 13,
        trusted_semantic_success: 6,
        deterministic_success: 11,
        te_valid: 13,
        ta_valid: 13,
        both_pece_trusted: 13,
      },
      direct_arm: {
        accepted_answers: "0/24",
        semantic_metrics: "N/A — no rendered answers",
      },
      task_evaluator_concordance: { agree: 20, eligible: 27, rate: 0.74 },
      truth_auditor_concordance: { agree: 22, eligible: 27, rate: 0.81 },
      original_terminal: "blocked_evaluator_integrity",
      audited_replay_terminal: "answer_generation_bottleneck_confirmed",
      created_at: "2026-07-17T00:00:00Z",
    },
  ],
};

async function stubEvaluationReplayRoutes(page: import("@playwright/test").Page) {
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

  await page.route("**/api/agent/answerability-generation-evaluation-replays**", async (route) => {
    const url = route.request().url();
    if (url.match(/answerability-generation-evaluation-replays\/[^/?]+/)) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(REPLAY_LIST_STUB.replays[0]),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(REPLAY_LIST_STUB),
    });
  });
}

test.describe("Authorized D-103 Evaluation Replay panel", () => {
  test("renders panel, notice, replay evidence, and terminal decisions", async ({ page }) => {
    await stubEvaluationReplayRoutes(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("authorized-evaluation-replay-section");
    await expect(section).toBeVisible();
    await expect(page.getByTestId("authorized-evaluation-replay-panel")).toBeVisible();
    await expect(page.getByTestId("authorized-evaluation-replay-notice")).toContainText(
      "re-evaluated",
    );
    await expect(page.getByTestId("replay-source-comparison")).toHaveText(
      "agicmp-5dca6bf7ecf3a44879d5845cda27",
    );
    await expect(page.getByTestId("replay-authorization")).toContainText(
      "evalcauth-230e9694855d26e3af5d6b26",
    );
    await expect(page.getByTestId("replay-selected-task-evaluator")).toContainText(
      "cand-fallback-antigravity",
    );
    await expect(page.getByTestId("replay-selected-truth-auditor")).toContainText(
      "cand-routerbot-local-codex",
    );
    await expect(page.getByTestId("replay-eligible-answers")).toHaveText("27");
    await expect(page.getByTestId("replay-excluded-answers")).toHaveText("45");
    await expect(page.getByTestId("replay-model-conditioned")).toContainText("trusted semantic 5");
    await expect(page.getByTestId("replay-oracle-conditioned")).toContainText("trusted semantic 6");
    await expect(page.getByTestId("replay-direct-arm")).toContainText("N/A");
    await expect(page.getByTestId("replay-te-concordance")).toContainText("74%");
    await expect(page.getByTestId("replay-ta-concordance")).toContainText("81%");
    await expect(page.getByTestId("replay-trusted-semantic-successes")).toContainText("model 5");
    await expect(page.getByTestId("replay-original-terminal")).toHaveText(
      "blocked_evaluator_integrity",
    );
    await expect(page.getByTestId("replay-audited-terminal")).toHaveText(
      "answer_generation_bottleneck_confirmed",
    );
    await expect(page.getByTestId("replay-authorization-status")).toHaveText("consumed");
  });

  test("forbidden controls are absent", async ({ page }) => {
    await stubEvaluationReplayRoutes(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("authorized-evaluation-replay-section");
    await expect(section).toBeVisible();

    const forbidden = [
      /regenerate answer/i,
      /edit answer/i,
      /change deterministic result/i,
      /mark evaluator correct/i,
      /exclude disagreement/i,
      /reuse authorization/i,
      /reactivate authorization/i,
      /make evaluator global/i,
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
