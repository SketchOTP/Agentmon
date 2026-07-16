import { expect, test } from "@playwright/test";

const CALIBRATION_RUNS_STUB = {
  notice: "Evaluator calibration judges the judges. It does not repair Main Agent answers.",
  runs: [
    {
      run_id: "evalcal-d104-stub",
      request_id: "d104-evaluator-confirmation-1",
      corpus_id: "evaluator-calibration-corpus",
      corpus_version: "1",
      partition: "confirmation",
      terminal_decision: "evaluator_integrity_still_blocked",
      authorization_id: null,
      created_at: "2026-07-16T00:00:00Z",
      diagnostic_case_count: 25,
      confirmation_case_count: 24,
      task_evaluator_identity: {
        resolved_provider: "default_chat",
        resolved_model: "local-model",
      },
      truth_auditor_identity: {
        resolved_provider: "default_chat",
        resolved_model: "local-model",
      },
      task_evaluator_prompt_version: "task-evaluator-calibrated@1",
      truth_auditor_prompt_version: "truth-auditor-calibrated@1",
      task_evaluator_metrics: {
        balanced_accuracy: 0.42,
        false_positive: 11,
        false_negative: 0,
        oracle_concordance: 0.54,
        valid_structured_output_rate: 1.0,
        trusted_evidence_rate: 1.0,
      },
      truth_auditor_metrics: {
        balanced_accuracy: 0.5,
        false_positive: 11,
        false_negative: 0,
        oracle_concordance: 0.54,
        valid_structured_output_rate: 1.0,
        trusted_evidence_rate: 1.0,
      },
      stability: {
        task_evaluator: { repeat_verdict_agreement: 1.0 },
        truth_auditor: { repeat_verdict_agreement: 1.0 },
      },
      role_leakage: {
        task_evaluator_truth_role_leakage_rate: 0.0,
        truth_auditor_task_role_leakage_rate: 0.0,
      },
      denominator: {
        original: {
          task_evaluator_concordance: "48/69",
          truth_auditor_concordance: "21/69",
        },
        audited: {
          task_evaluator_concordance: "21/25",
          truth_auditor_concordance: "21/25",
        },
      },
    },
  ],
};

const CALIBRATION_CORPUS_STUB = {
  corpus_id: "evaluator-calibration-corpus",
  corpus_version: "1",
  corpus_fingerprint: "abc123",
  diagnostic_case_count: 25,
  confirmation_case_count: 24,
  class_balance: { balanced: true },
  cases: [],
  notice: "Evaluator calibration judges the judges. It does not repair Main Agent answers.",
};

async function stubCalibrationApis(
  page: import("@playwright/test").Page,
  runs: unknown = CALIBRATION_RUNS_STUB,
  corpus: unknown = CALIBRATION_CORPUS_STUB,
) {
  await page.route("**/api/agent/evaluator-calibration-runs*", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(runs),
    });
  });
  await page.route("**/api/agent/evaluator-calibration-corpus*", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(corpus),
    });
  });
}

test.describe("Evaluator Calibration panel", () => {
  test("renders panel, identities, metrics, and judges-the-judges notice", async ({ page }) => {
    await stubCalibrationApis(page);
    await page.goto("/provider-lab");
    await expect(page.getByTestId("evaluator-calibration-section")).toBeVisible();
    await expect(page.getByTestId("evaluator-calibration-panel")).toBeVisible();
    await expect(page.getByTestId("evaluator-calibration-notice")).toContainText(
      "judges the judges",
    );
    await expect(page.getByTestId("calibration-task-evaluator-identity")).toContainText(
      "default_chat",
    );
    await expect(page.getByTestId("calibration-truth-auditor-identity")).toContainText(
      "default_chat",
    );
    await expect(page.getByTestId("calibration-corpus-version")).toContainText(
      "evaluator-calibration-corpus@1",
    );
    await expect(page.getByTestId("calibration-diagnostic-count")).toHaveText("25");
    await expect(page.getByTestId("calibration-confirmation-count")).toHaveText("24");
    await expect(page.getByTestId("calibration-partition")).toHaveText("confirmation");
    await expect(page.getByTestId("calibration-te-balanced-accuracy")).toContainText("%");
    await expect(page.getByTestId("calibration-ta-balanced-accuracy")).toContainText("%");
    await expect(page.getByTestId("calibration-te-false-positives")).toHaveText("11");
    await expect(page.getByTestId("calibration-te-false-negatives")).toHaveText("0");
    await expect(page.getByTestId("calibration-ta-false-positives")).toHaveText("11");
    await expect(page.getByTestId("calibration-ta-false-negatives")).toHaveText("0");
    await expect(page.getByTestId("calibration-te-oracle-concordance")).toContainText("%");
    await expect(page.getByTestId("calibration-ta-oracle-concordance")).toContainText("%");
    await expect(page.getByTestId("calibration-te-repeat-stability")).toContainText("%");
    await expect(page.getByTestId("calibration-ta-repeat-stability")).toContainText("%");
    await expect(page.getByTestId("calibration-te-role-leakage")).toContainText("%");
    await expect(page.getByTestId("calibration-ta-role-leakage")).toContainText("%");
    await expect(page.getByTestId("calibration-te-structured-output")).toContainText("%");
    await expect(page.getByTestId("calibration-ta-pece-trust")).toContainText("%");
    await expect(page.getByTestId("calibration-original-te-concordance")).toHaveText("48/69");
    await expect(page.getByTestId("calibration-audited-te-concordance")).toHaveText("21/25");
    await expect(page.getByTestId("calibration-original-ta-concordance")).toHaveText("21/69");
    await expect(page.getByTestId("calibration-audited-ta-concordance")).toHaveText("21/25");
    await expect(page.getByTestId("calibration-terminal-decision")).toHaveText(
      "evaluator_integrity_still_blocked",
    );
    await expect(page.getByTestId("calibration-authorization-scope")).toHaveText("none");
  });

  test("renders authorization scope when present", async ({ page }) => {
    const withAuth = structuredClone(CALIBRATION_RUNS_STUB);
    withAuth.runs[0].authorization_id = "evalauth-stub";
    withAuth.runs[0].terminal_decision = "evaluator_calibration_validated";
    await stubCalibrationApis(page, withAuth);
    await page.goto("/provider-lab");
    await expect(page.getByTestId("calibration-authorization-scope")).toHaveText(
      "semantic_remediation_evaluation_only",
    );
    await expect(page.getByTestId("calibration-terminal-decision")).toHaveText(
      "evaluator_calibration_validated",
    );
  });

  test("forbidden controls are absent", async ({ page }) => {
    await stubCalibrationApis(page);
    await page.goto("/provider-lab");
    const section = page.getByTestId("evaluator-calibration-section");
    await expect(section.getByRole("button", { name: /edit expected/i })).toHaveCount(0);
    await expect(section.getByRole("button", { name: /mark evaluator correct/i })).toHaveCount(0);
    await expect(section.getByRole("button", { name: /rewrite answer/i })).toHaveCount(0);
    await expect(section.getByRole("button", { name: /force authorization/i })).toHaveCount(0);
    await expect(section.getByRole("button", { name: /award xp/i })).toHaveCount(0);
    await expect(section.getByRole("button", { name: /run golden eval/i })).toHaveCount(0);
    await expect(section.getByRole("button", { name: /evolve now/i })).toHaveCount(0);
  });
});
