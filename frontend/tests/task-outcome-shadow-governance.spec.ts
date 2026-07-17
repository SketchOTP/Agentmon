import { expect, test } from "@playwright/test";

const SHADOW_ONLY_NOTICE =
  "Shadow verification does not change task outcomes, XP, badges, skills, Golden Eval, or evolution.";

const UNVERIFIED_NOTICE =
  "Unverified means objective proof is insufficient. It does not mean the task passed or failed.";

const GOVERNANCE_STUB = {
  notice: SHADOW_ONLY_NOTICE,
  unverified_notice: UNVERIFIED_NOTICE,
  shadows: [
    {
      shadow_id: "tosg-stub-001",
      task_id: "task-d113-1",
      attempt_id: "attempt-d113-1",
      verification_state: "verified_fail",
      coverage_state: "fully_verifiable",
      legacy_task_verdict: "pass",
      legacy_truth_status: "clear",
      concordance_classification: "verified_fail_legacy_pass",
      combined_truth_state: "completion_failed",
      governance_effect: "shadow_only",
      governance_candidate_state: "verified_failure",
      authority_status: "shadow_only",
      category: "structured_output",
      high_severity_tags: ["verified_fail_legacy_pass"],
      severity_explanation: "Shadow verified fail disagrees with legacy pass verdict.",
      created_at: "2026-07-17T16:00:00Z",
    },
  ],
};

const COHORT_STUB = {
  notice: SHADOW_ONLY_NOTICE,
  unverified_notice: UNVERIFIED_NOTICE,
  cohorts: [
    {
      cohort_id: "shadow-task-verification-cohort",
      request_id: "cohort-d113-stub",
      cohort_version: 1,
      terminal_decision: "shadow_governance_validated",
      category_distribution: {
        structured_output: 4,
        open_ended: 2,
      },
      metrics: {
        coverage_rate: 0.75,
        verified_pass_count: 3,
        verified_fail_count: 1,
        unverified_count: 1,
        invalid_evidence_count: 0,
        verification_blocked_count: 1,
        concordance_counts: {
          verified_pass_legacy_pass: 2,
          verified_fail_legacy_pass: 1,
          truth_conflict: 1,
        },
        combined_truth_counts: {
          completion_verified_truth_clear: 2,
          completion_failed: 1,
          completion_unverified: 1,
        },
        governance_candidate_counts: {
          eligible_verified_success: 2,
          verified_failure: 1,
          unverified: 1,
          blocked: 1,
        },
        by_category: {
          structured_output: {
            total: 4,
            verified_pass: 2,
            verified_fail: 1,
            unverified: 1,
          },
          open_ended: {
            total: 2,
            verification_blocked: 1,
            unverified: 1,
          },
        },
        high_severity_tag_count: 1,
      },
      created_at: "2026-07-17T16:05:00Z",
    },
  ],
};

const CONCORDANCE_STUB = {
  notice: SHADOW_ONLY_NOTICE,
  unverified_notice: UNVERIFIED_NOTICE,
  shadows: [
    {
      shadow_id: "tosg-concordance-001",
      concordance_classification: "verified_pass_legacy_pass",
      combined_truth_state: "completion_verified_truth_clear",
      verification_state: "verified_pass",
      legacy_task_verdict: "pass",
    },
    {
      shadow_id: "tosg-concordance-002",
      concordance_classification: "truth_conflict",
      combined_truth_state: "completion_verified_truth_failed",
      verification_state: "verified_pass",
      legacy_task_verdict: "fail",
    },
  ],
};

const DISAGREEMENT_STUB = {
  notice: SHADOW_ONLY_NOTICE,
  unverified_notice: UNVERIFIED_NOTICE,
  shadows: [
    {
      shadow_id: "tosg-disagreement-001",
      concordance_classification: "verified_fail_legacy_pass",
      high_severity_tags: ["verified_fail_legacy_pass"],
      severity_explanation: "High-severity disagreement: verified fail vs legacy pass.",
      verification_state: "verified_fail",
      legacy_task_verdict: "pass",
    },
  ],
};

async function stubProviderLabAndShadowGovernance(page: import("@playwright/test").Page) {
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

  await page.route("**/api/agent/task-verifications**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ verifications: [], notice: "" }),
    });
  });

  await page.route("**/api/agent/task-outcome-shadow-governance**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(GOVERNANCE_STUB),
    });
  });

  await page.route("**/api/agent/task-outcome-shadow-cohorts**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(COHORT_STUB),
    });
  });

  await page.route("**/api/agent/task-outcome-shadow-concordance**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(CONCORDANCE_STUB),
    });
  });

  await page.route("**/api/agent/task-outcome-shadow-disagreements**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(DISAGREEMENT_STUB),
    });
  });

  await page.route("**/api/agent/task-obligation-evaluator-selections**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ selections: [], notice: "" }),
    });
  });

  await page.route("**/api/agent/hybrid-task-evaluator-selections**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ selections: [], notice: "" }),
    });
  });

  await page.route("**/api/agent/task-evaluator-reselections**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ selections: [], notice: "" }),
    });
  });
}

test.describe("Task Outcome Shadow Governance panel", () => {
  test("renders panel, shadow-only language, metrics, concordance, truth, categories, disagreements, eligibility", async ({
    page,
  }) => {
    await stubProviderLabAndShadowGovernance(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("task-outcome-shadow-governance-section");
    await expect(section).toBeVisible();
    await expect(page.getByTestId("task-outcome-shadow-governance-panel")).toBeVisible();

    await expect(page.getByTestId("tosg-shadow-only-notice")).toHaveText(SHADOW_ONLY_NOTICE);
    await expect(page.getByTestId("tosg-unverified-notice")).toHaveText(UNVERIFIED_NOTICE);

    await expect(page.getByTestId("tosg-coverage")).toHaveText("75%");
    await expect(page.getByTestId("tosg-verified-pass")).toHaveText("3");
    await expect(page.getByTestId("tosg-verified-fail")).toHaveText("1");
    await expect(page.getByTestId("tosg-unverified")).toHaveText("1");
    await expect(page.getByTestId("tosg-invalid-evidence")).toHaveText("0");
    await expect(page.getByTestId("tosg-blocked")).toHaveText("1");

    await expect(page.getByTestId("tosg-legacy-concordance")).toContainText(
      "verified_pass_legacy_pass: 2",
    );
    await expect(page.getByTestId("tosg-legacy-concordance")).toContainText(
      "verified_fail_legacy_pass: 1",
    );
    await expect(page.getByTestId("tosg-legacy-concordance")).toContainText("truth_conflict: 1");

    await expect(page.getByTestId("tosg-truth-interaction")).toContainText(
      "completion_verified_truth_clear: 2",
    );
    await expect(page.getByTestId("tosg-truth-interaction")).toContainText("completion_failed: 1");
    await expect(page.getByTestId("tosg-truth-interaction")).toContainText(
      "completion_unverified: 1",
    );

    await expect(page.getByTestId("tosg-category-breakdown")).toContainText("structured_output");
    await expect(page.getByTestId("tosg-category-breakdown")).toContainText("open_ended");

    await expect(page.getByTestId("tosg-high-severity-disagreements")).toContainText(
      "tosg-disagreement-001",
    );
    await expect(page.getByTestId("tosg-high-severity-disagreements")).toContainText(
      "verified_fail_legacy_pass",
    );
    await expect(page.getByTestId("tosg-high-severity-disagreements")).toContainText(
      "High-severity disagreement",
    );

    await expect(page.getByTestId("tosg-terminal-decision")).toHaveText(
      "shadow_governance_validated",
    );
    await expect(page.getByTestId("tosg-future-governance-eligibility")).toContainText(
      "authority_status=shadow_only",
    );
    await expect(page.getByTestId("tosg-future-governance-eligibility")).toContainText(
      "eligible_verified_success: 2",
    );

    await expect(page.getByTestId("tosg-state-verified_fail")).toHaveAttribute("aria-current", "true");
    await expect(page.getByTestId("tosg-state-verified_pass")).not.toHaveAttribute("aria-current");
    await expect(page.getByTestId("tosg-state-unverified")).not.toHaveAttribute("aria-current");
    await expect(page.getByTestId("tosg-state-invalid_evidence")).not.toHaveAttribute(
      "aria-current",
    );
    await expect(page.getByTestId("tosg-state-verification_blocked")).not.toHaveAttribute(
      "aria-current",
    );
  });

  test("forbidden controls are absent from panel HTML", async ({ page }) => {
    await stubProviderLabAndShadowGovernance(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("task-outcome-shadow-governance-section");
    await expect(section).toBeVisible();

    const panelHtml = await page.getByTestId("task-outcome-shadow-governance-panel").innerHTML();
    const forbidden = [
      /apply verification/i,
      /replace verdict/i,
      /award xp/i,
      /promote skill/i,
      /grant badge/i,
      /run golden eval/i,
      /\bevolve\b/i,
      /replace evaluator/i,
    ];

    for (const pattern of forbidden) {
      await expect(section.getByRole("button", { name: pattern })).toHaveCount(0);
      expect(panelHtml).not.toMatch(pattern);
    }
  });
});
