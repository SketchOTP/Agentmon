import { expect, test } from "@playwright/test";

const CATEGORY_SCOPED_NOTICE =
  "Readiness is category-scoped and does not change current task outcomes or rewards.";

const POSITIVE_NEGATIVE_NOTICE =
  "A profile may be ready to prove specific failures without being ready to prove complete success.";

const PROFILE_STUB = {
  notice: CATEGORY_SCOPED_NOTICE,
  positive_negative_notice: POSITIVE_NEGATIVE_NOTICE,
  profiles: [
    {
      profile_id: "exact_response_contract",
      version: "1",
      description: "Tasks whose required response structure can be verified deterministically.",
      required_verification_modes: ["response_contract"],
      required_adapter_ids: ["response-contract-verifier-v1"],
    },
    {
      profile_id: "artifact_delivery",
      version: "1",
      description: "Tasks that require artifact presence and content verification.",
    },
  ],
};

const READINESS_STUB = {
  notice: CATEGORY_SCOPED_NOTICE,
  positive_negative_notice: POSITIVE_NEGATIVE_NOTICE,
  readiness: [
    {
      readiness_id: "vgr-stub-1",
      profile_id: "exact_response_contract",
      profile_version: "1",
      cohort_id: "vgc-stub",
      policy_version: "verification-governance-readiness-v1",
      positive_authority_state: "insufficient_positive_cases",
      negative_authority_state: "ready_for_bounded_authority_trial",
      overall_state: "partial_readiness",
      metrics: {
        eligible_attempts: 17,
        verified_passes: 2,
        verified_failures: 15,
        fully_verifiable_rate: 0.9,
        adapter_invocation_count: 17,
        adapter_success_count: 16,
        adapter_blocked_count: 1,
        adapter_invalid_count: 0,
      },
      blocking_reasons: ["insufficient_verified_passes"],
      high_severity_disagreements: [
        {
          attempt_id: "attempt-1",
          tags: ["verified_fail_legacy_pass"],
          explained: true,
        },
      ],
      authority_status: "read_only_recommendation",
      created_at: "2026-07-17T21:00:00Z",
    },
    {
      readiness_id: "vgr-stub-2",
      profile_id: "artifact_delivery",
      positive_authority_state: "insufficient_sample",
      negative_authority_state: "insufficient_sample",
      overall_state: "insufficient_evidence",
      metrics: {
        eligible_attempts: 1,
        verified_passes: 0,
        verified_failures: 1,
        fully_verifiable_rate: 0.5,
      },
      blocking_reasons: ["insufficient_eligible_real_attempts", "fully_verifiable_rate"],
      high_severity_disagreements: [],
    },
    {
      readiness_id: "vgr-stub-3",
      profile_id: "api_operation",
      positive_authority_state: "metadata_insufficient",
      negative_authority_state: "adapter_gap",
      overall_state: "blocked",
      metrics: { eligible_attempts: 0 },
      blocking_reasons: ["metadata_insufficient", "adapter_gap"],
      high_severity_disagreements: [],
    },
  ],
};

const COHORT_STUB = {
  notice: CATEGORY_SCOPED_NOTICE,
  positive_negative_notice: POSITIVE_NEGATIVE_NOTICE,
  cohorts: [
    {
      cohort_id: "verification-governance-readiness-cohort-v1",
      request_id: "d114-verification-governance-readiness-1",
      terminal_decision: "governance_readiness_evidence_insufficient",
      profile_distribution: {
        exact_response_contract: 17,
        unassigned: 7,
      },
      metrics: {},
    },
  ],
};

const FORBIDDEN_CONTROL_PATTERNS = [
  /enable authority/i,
  /replace evaluator/i,
  /apply readiness/i,
  /count unverified as pass/i,
  /ignore evidence failure/i,
  /award XP/i,
  /promote skill/i,
  /grant badge/i,
  /run Golden Eval/i,
  /evolve now/i,
];

async function stubReadinessApis(page: import("@playwright/test").Page) {
  // Only stub D-114 endpoints + status. Sibling panels use the live backend shapes.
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

  await page.route("**/api/agent/verification-governance-profiles**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(PROFILE_STUB),
    });
  });
  // Register readiness before cohorts so the more-specific cohorts route wins (last match).
  await page.route("**/api/agent/verification-governance-readiness**", async (route) => {
    const url = route.request().url();
    if (url.includes("verification-governance-readiness-cohorts")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(COHORT_STUB),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(READINESS_STUB),
    });
  });
}

test.describe("D-114 Verification Governance Readiness", () => {
  test.beforeEach(async ({ page }) => {
    await stubReadinessApis(page);
  });

  test("readiness panel and profile metrics render", async ({ page }) => {
    await page.goto("/provider-lab");
    const panel = page.getByTestId("verification-governance-readiness-panel");
    await expect(panel).toBeVisible({ timeout: 20000 });
    await expect(page.getByRole("heading", { name: "Verification Governance Readiness" })).toBeVisible();
    await expect(page.getByTestId("vgr-category-scoped-warning")).toContainText(
      CATEGORY_SCOPED_NOTICE,
    );
    await expect(page.getByTestId("vgr-positive-negative-notice")).toContainText(
      POSITIVE_NEGATIVE_NOTICE,
    );
    await expect(page.getByTestId("vgr-profile-exact_response_contract")).toBeVisible();
    await expect(page.getByTestId("vgr-eligible-exact_response_contract")).toContainText("17");
    await expect(page.getByTestId("vgr-pass-fail-exact_response_contract")).toContainText("2");
    await expect(page.getByTestId("vgr-pass-fail-exact_response_contract")).toContainText("15");
    await expect(page.getByTestId("vgr-coverage-exact_response_contract")).toBeVisible();
    await expect(page.getByTestId("vgr-adapter-exact_response_contract")).toBeVisible();
  });

  test("positive and negative readiness render separately", async ({ page }) => {
    await page.goto("/provider-lab");
    await expect(page.getByTestId("vgr-positive-exact_response_contract")).toContainText(
      "insufficient_positive_cases",
      { timeout: 20000 },
    );
    await expect(page.getByTestId("vgr-negative-exact_response_contract")).toContainText(
      "ready_for_bounded_authority_trial",
    );
  });

  test("insufficient sample coverage metadata adapter blockers render", async ({ page }) => {
    await page.goto("/provider-lab");
    await expect(page.getByTestId("vgr-positive-artifact_delivery")).toContainText(
      "insufficient_sample",
      { timeout: 20000 },
    );
    await expect(page.getByTestId("vgr-blocking-artifact_delivery")).toContainText(
      "fully_verifiable_rate",
    );
    await expect(page.getByTestId("vgr-blocking-api_operation")).toContainText("metadata_insufficient");
    await expect(page.getByTestId("vgr-blocking-api_operation")).toContainText("adapter_gap");
  });

  test("high-severity disagreements and overall state render", async ({ page }) => {
    await page.goto("/provider-lab");
    await expect(page.getByTestId("vgr-disagreements-exact_response_contract")).toContainText(
      "verified_fail_legacy_pass",
      { timeout: 20000 },
    );
    await expect(page.getByTestId("vgr-overall-exact_response_contract")).toContainText(
      "partial_readiness",
    );
  });

  test("no forbidden authority or reward controls", async ({ page }) => {
    await page.goto("/provider-lab");
    const panel = page.getByTestId("verification-governance-readiness-panel");
    await expect(panel).toBeVisible({ timeout: 20000 });
    const text = await panel.innerText();
    for (const pattern of FORBIDDEN_CONTROL_PATTERNS) {
      expect(text).not.toMatch(pattern);
    }
    await expect(panel.locator("button")).toHaveCount(0);
    await expect(panel.locator('input[type="checkbox"]')).toHaveCount(0);
  });
});
