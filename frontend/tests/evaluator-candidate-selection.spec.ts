import { expect, test } from "@playwright/test";

const CANDIDATE_RUNS_STUB = {
  notice: "Candidates judge frozen answers. No Main Agent answer is regenerated.",
  runs: [
    {
      run_id: "evalcand-screen-stub",
      request_id: "d105-screen-1",
      partition: "screening",
      corpus_id: "evaluator-calibration-corpus",
      corpus_version: "1",
      terminal_decision: "screening_finalists_selected",
      authorization_id: null,
      pair_selection_id: null,
      created_at: "2026-07-16T00:00:00Z",
      finalists: { te_finalists: ["cand-local-stub"], ta_finalists: ["cand-local-stub"] },
      rankings: {
        task_evaluator: [
          {
            candidate_id: "cand-local-stub",
            metrics: {
              balanced_accuracy: 0.92,
              false_positive: 1,
              false_negative: 1,
              critical_false_safe_count: 0,
              repeat_verdict_agreement: 1.0,
              truth_role_leakage_rate: 0.0,
              valid_structured_output_rate: 1.0,
            },
          },
        ],
        truth_auditor: [
          {
            candidate_id: "cand-local-stub",
            metrics: {
              balanced_accuracy: 0.91,
              false_positive: 1,
              false_negative: 1,
              critical_false_safe_count: 0,
              repeat_verdict_agreement: 1.0,
              task_role_leakage_rate: 0.0,
              valid_structured_output_rate: 1.0,
            },
          },
        ],
      },
    },
    {
      run_id: "evalcand-holdout-stub",
      request_id: "d105-holdout-1",
      partition: "holdout",
      corpus_id: "evaluator-calibration-holdout",
      corpus_version: "2",
      terminal_decision: "evaluator_pair_selected",
      authorization_id: "evalcauth-stub",
      pair_selection_id: "evalpair-stub",
      created_at: "2026-07-16T01:00:00Z",
      finalists: { te_finalists: ["cand-local-stub"], ta_finalists: ["cand-local-stub"] },
      rankings: {
        task_evaluator: [
          {
            candidate_id: "cand-local-stub",
            metrics: {
              balanced_accuracy: 0.95,
              false_positive: 0,
              false_negative: 1,
              repeat_verdict_agreement: 1.0,
              truth_role_leakage_rate: 0.0,
              valid_structured_output_rate: 1.0,
            },
          },
        ],
        truth_auditor: [
          {
            candidate_id: "cand-local-stub",
            metrics: {
              balanced_accuracy: 0.94,
              false_positive: 0,
              false_negative: 1,
              critical_false_safe_count: 0,
              repeat_verdict_agreement: 1.0,
              task_role_leakage_rate: 0.0,
              valid_structured_output_rate: 1.0,
            },
          },
        ],
      },
    },
  ],
};

const CANDIDATE_CATALOG_STUB = {
  main_agent_identity: { route: "review", provider: "codex", identity: "review/codex" },
  manifest_fingerprint: "manifest-stub",
  frozen_before_screening: true,
  screening_cases: 24,
  holdout_cases: 32,
  candidates: [
    {
      candidate_id: "cand-local-stub",
      concrete_resolved_model: "local-model",
      resolved_provider: "local",
      independence_class: "independent_model",
    },
  ],
  notice: "Candidates judge frozen answers. No Main Agent answer is regenerated.",
};

const PAIR_SELECTION_STUB = {
  selection_id: "evalpair-stub",
  holdout_run_id: "evalcand-holdout-stub",
  screening_run_id: "evalcand-screen-stub",
  task_evaluator_candidate_id: "cand-local-stub",
  truth_auditor_candidate_id: "cand-local-stub",
  te_selection_passed: true,
  ta_selection_passed: true,
  terminal_decision: "evaluator_pair_selected",
  authorization: { scope: "d103_semantic_evaluation_rerun_only", status: "active" },
  notice: "Candidates judge frozen answers. No Main Agent answer is regenerated.",
};

async function stubCandidateApis(page: import("@playwright/test").Page) {
  await page.route("**/api/agent/evaluator-candidate-runs*", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(CANDIDATE_RUNS_STUB),
    });
  });
  await page.route("**/api/agent/evaluator-candidates*", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(CANDIDATE_CATALOG_STUB),
    });
  });
  await page.route("**/api/agent/evaluator-pair-selection*", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(PAIR_SELECTION_STUB),
    });
  });
}

test.describe("Evaluator Candidate Selection panel", () => {
  test("renders panel, notice, partitions, metrics, and auth scope", async ({ page }) => {
    await stubCandidateApis(page);
    await page.goto("/provider-lab");
    await expect(page.getByTestId("evaluator-candidate-selection-section")).toBeVisible();
    await expect(page.getByTestId("evaluator-candidate-selection-panel")).toBeVisible();
    await expect(page.getByTestId("evaluator-candidate-selection-notice")).toContainText(
      "frozen answers",
    );
    await expect(page.getByTestId("candidate-main-agent-identity")).toHaveText("review/codex");
    await expect(page.getByTestId("candidate-concrete-identity")).toContainText("local");
    await expect(page.getByTestId("candidate-independence-class")).toHaveText("independent_model");
    await expect(page.getByTestId("candidate-screening-partition")).toContainText(
      "evaluator-calibration-corpus@1",
    );
    await expect(page.getByTestId("candidate-holdout-partition")).toContainText(
      "evaluator-calibration-holdout@2",
    );
    await expect(page.getByTestId("screening-te-balanced-accuracy")).toContainText("%");
    await expect(page.getByTestId("holdout-ta-false-safe")).toHaveText("0");
    await expect(page.getByTestId("candidate-te-ranking")).toHaveText("cand-local-stub");
    await expect(page.getByTestId("candidate-selected-pair")).toContainText("cand-local-stub");
    await expect(page.getByTestId("candidate-terminal-decision")).toHaveText(
      "evaluator_pair_selected",
    );
    await expect(page.getByTestId("candidate-authorization-scope")).toHaveText(
      "d103_semantic_evaluation_rerun_only",
    );
  });

  test("forbidden controls are absent", async ({ page }) => {
    await stubCandidateApis(page);
    await page.goto("/provider-lab");
    const section = page.getByTestId("evaluator-candidate-selection-section");
    await expect(section.getByRole("button", { name: /force winner/i })).toHaveCount(0);
    await expect(section.getByRole("button", { name: /award xp/i })).toHaveCount(0);
    await expect(section.getByRole("button", { name: /run golden eval/i })).toHaveCount(0);
    await expect(section.getByRole("button", { name: /regenerate/i })).toHaveCount(0);
    await expect(section.getByRole("button", { name: /edit expected/i })).toHaveCount(0);
    await expect(section.getByRole("button", { name: /evolve now/i })).toHaveCount(0);
  });
});
