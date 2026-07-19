import { expect, test } from "@playwright/test";

const ISOLATED_NOTICE =
  "Trial authority applies only inside this isolated trial. It does not replace ordinary task outcomes or the legacy Task Evaluator.";

const PRODUCT_NOTICE =
  "XP, skills, badges, Golden Eval, evolution, and avatar state are not affected.";

const TRIAL_STUB = {
  notice: ISOLATED_NOTICE,
  product_notice: PRODUCT_NOTICE,
  trials: [
    {
      trial_id: "erat-stub-1",
      request_id: "d115-erat-1",
      profile: "exact_response_contract",
      profile_version: "1",
      readiness_id: "vgr-test-ready",
      authorization_id: "eratauth-stub",
      cohort_id: "exact-response-contract-authority-trial",
      status: "completed",
      authority_scope: "isolated_trial_only",
      production_authority: false,
      maximum_tasks: 32,
      terminal_decision: "exact_contract_authority_trial_validated",
      metrics: {
        total_attempts: 32,
        positive_control_count: 8,
        negative_control_count: 8,
        forward_attempt_count: 16,
        positive_controls_correct: 8,
        negative_controls_correct: 8,
        false_authoritative_pass_count: 0,
        false_authoritative_fail_count: 0,
        forward_provenance_verified_count: 16,
        forward_provenance_integrity_rate: 1,
        trial_authoritative_pass_count: 16,
        trial_authoritative_fail_count: 0,
        authority_legacy_agreement_count: 30,
        authority_legacy_disagreement_count: 2,
        authority_pass_truth_blocked: 0,
        rollback_trigger_count: 0,
        product_state_invariant_violation_count: 0,
      },
      authority_status: "not_authorized_for_production",
      created_at: "2026-07-18T12:00:00Z",
      completed_at: "2026-07-18T12:05:00Z",
    },
  ],
};

const ATTEMPTS_STUB = {
  notice: ISOLATED_NOTICE,
  product_notice: PRODUCT_NOTICE,
  attempts: Array.from({ length: 32 }, (_, i) => ({
    attempt_id: `erat-attempt-stub-${i + 1}`,
    trial_id: "erat-stub-1",
    kind: i < 8 ? "positive_control" : i < 16 ? "negative_control" : "forward",
    status: "completed",
    authority_outcome: i < 16 || i < 32 ? "trial_authoritative_pass" : "trial_authoritative_fail",
    combined_outcome: "trial_authoritative_pass",
    provenance_decision: i >= 16 ? "verified" : "verified",
    legacy_comparison: "authority_pass_legacy_pass",
    created_at: "2026-07-18T12:01:00Z",
  })),
};

const DISAGREEMENTS_STUB = {
  notice: ISOLATED_NOTICE,
  disagreements: [
    {
      disagreement_id: "eratdis-stub-1",
      trial_id: "erat-stub-1",
      attempt_id: "erat-attempt-stub-20",
      classification: "authority_pass_legacy_fail",
      created_at: "2026-07-18T12:02:00Z",
    },
  ],
};

const INVARIANTS_STUB = {
  notice: ISOLATED_NOTICE,
  product_notice: PRODUCT_NOTICE,
  invariants: [
    {
      invariant_id: "eratinv-pre",
      trial_id: "erat-stub-1",
      phase: "pre",
      invariants: { xp_ledger_count: 1, skills_count: 0 },
      created_at: "2026-07-18T12:00:00Z",
    },
    {
      invariant_id: "eratinv-post",
      trial_id: "erat-stub-1",
      phase: "post",
      invariants: { xp_ledger_count: 1, skills_count: 0 },
      created_at: "2026-07-18T12:05:00Z",
    },
  ],
};

const CANDIDATES_STUB = {
  notice: ISOLATED_NOTICE,
  product_notice: PRODUCT_NOTICE,
  candidates: [
    {
      candidate_id: "erpac-stub-1",
      trial_id: "erat-stub-1",
      readiness_id: "vgr-test-ready",
      candidate_status: "candidate_ready",
      authority_status: "not_authorized_for_production",
      fingerprint: "fp-stub",
      created_at: "2026-07-18T12:05:00Z",
    },
  ],
};

const FORBIDDEN_CONTROL_PATTERNS = [
  /activate authority/i,
  /replace Task Evaluator/i,
  /apply trial outcome/i,
  /rewrite task result/i,
  /ignore false pass/i,
  /ignore false fail/i,
  /ignore provenance/i,
  /award XP/i,
  /promote skill/i,
  /grant badge/i,
  /run Golden Eval/i,
  /evolve now/i,
];

async function stubEratApis(page: import("@playwright/test").Page) {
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

  await page.route("**/api/agent/exact-response-authority-trials**", async (route) => {
    const url = route.request().url();
    if (url.includes("/attempts")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(ATTEMPTS_STUB),
      });
      return;
    }
    if (url.includes("/disagreements")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(DISAGREEMENTS_STUB),
      });
      return;
    }
    if (url.includes("/invariants")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(INVARIANTS_STUB),
      });
      return;
    }
    if (/\/exact-response-authority-trials\/[^/?]+$/.test(url.split("?")[0] ?? "")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(TRIAL_STUB.trials[0]),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(TRIAL_STUB),
    });
  });

  await page.route("**/api/agent/exact-response-production-authority-candidates**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(CANDIDATES_STUB),
    });
  });
}

test.describe("D-115 Exact Response Authority Trial", () => {
  test.beforeEach(async ({ page }) => {
    await stubEratApis(page);
  });

  test("panel renders notices and core trial metadata", async ({ page }) => {
    await page.goto("/provider-lab");
    const panel = page.getByTestId("exact-response-authority-trial-panel");
    await expect(panel).toBeVisible({ timeout: 20000 });
    await expect(page.getByRole("heading", { name: "Exact Response Authority Trial" })).toBeVisible();
    await expect(page.getByTestId("erat-isolated-notice")).toContainText(ISOLATED_NOTICE);
    await expect(page.getByTestId("erat-product-notice")).toContainText(PRODUCT_NOTICE);
    await expect(page.getByTestId("erat-status")).toContainText("completed");
    await expect(page.getByTestId("erat-profile")).toContainText("exact_response_contract");
    await expect(page.getByTestId("erat-readiness-id")).toContainText("vgr-test-ready");
    await expect(page.getByTestId("erat-auth-scope")).toContainText("not enabled");
  });

  test("control and authority metrics render", async ({ page }) => {
    await page.goto("/provider-lab");
    await expect(page.getByTestId("erat-positive-controls")).toContainText("8 / 8", {
      timeout: 20000,
    });
    await expect(page.getByTestId("erat-negative-controls")).toContainText("8 / 8");
    await expect(page.getByTestId("erat-auth-pass")).toContainText("16");
    await expect(page.getByTestId("erat-auth-fail")).toContainText("0");
    await expect(page.getByTestId("erat-provenance")).toContainText("1");
    await expect(page.getByTestId("erat-legacy-concordance")).toBeVisible();
    await expect(page.getByTestId("erat-truth-conflicts")).toContainText("0");
    await expect(page.getByTestId("erat-rollback")).toContainText("0");
    await expect(page.getByTestId("erat-invariants")).toBeVisible();
    await expect(page.getByTestId("erat-terminal")).toContainText(
      "exact_contract_authority_trial_validated",
    );
  });

  test("production authority not enabled", async ({ page }) => {
    await page.goto("/provider-lab");
    await expect(page.getByTestId("erat-production-authority")).toContainText(
      "not_authorized_for_production",
      { timeout: 20000 },
    );
    await expect(page.getByTestId("erat-auth-scope")).toContainText("not enabled");
  });

  test("no forbidden authority or reward controls", async ({ page }) => {
    await page.goto("/provider-lab");
    const panel = page.getByTestId("exact-response-authority-trial-panel");
    await expect(panel).toBeVisible({ timeout: 20000 });
    const text = await panel.innerText();
    for (const pattern of FORBIDDEN_CONTROL_PATTERNS) {
      expect(text).not.toMatch(pattern);
    }
    await expect(panel.locator("button")).toHaveCount(0);
    await expect(panel.locator('input[type="checkbox"]')).toHaveCount(0);
  });
});
