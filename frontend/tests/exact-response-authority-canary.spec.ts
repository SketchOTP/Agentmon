import { expect, test } from "@playwright/test";

const CANARY_NOTICE =
  "This canary uses exact-response verification as completion authority only for eligible canary tasks.";

const PRODUCT_NOTICE =
  "Legacy evaluation continues in dual-run mode. XP, learning, skills, badges, Golden Eval, evolution, and avatar state remain disabled for canary tasks.";

const RESPONSE_NOTICE =
  "This completion decision is authoritative only within the bounded exact-response canary. It does not affect XP, skills, badges, Golden Eval, or evolution.";

const CANARY_STUB = {
  notice: CANARY_NOTICE,
  product_notice: PRODUCT_NOTICE,
  response_notice: RESPONSE_NOTICE,
  canaries: [
    {
      canary_id: "erac-stub-1",
      request_id: "d116-erac-1",
      profile: "exact_response_contract",
      profile_version: "1",
      readiness_id: "vgr-test-ready",
      trial_id: "erat-stub-1",
      production_candidate_id: "erpac-stub-1",
      authorization_id: "eracauth-stub",
      cohort_id: "exact-response-ordinary-pipeline-canary",
      status: "completed",
      kill_switch_status: "armed",
      authority_scope: "ordinary_pipeline_canary_only",
      production_authority: false,
      maximum_tasks: 24,
      maximum_duration_hours: 72,
      expires_at: "2026-07-21T12:00:00Z",
      terminal_decision: "exact_response_authority_canary_validated",
      metrics: {
        total_attempts: 24,
        maximum_tasks: 24,
        verified_pass_count: 24,
        verified_fail_count: 0,
        false_authoritative_pass_count: 0,
        false_authoritative_fail_count: 0,
        provenance_verified_count: 24,
        provenance_integrity_rate: 1,
        authority_legacy_agreement_count: 22,
        authority_legacy_disagreement_count: 2,
        unresolved_disagreement_count: 0,
        truth_blocked_count: 0,
        product_state_invariant_violation_count: 0,
      },
      authority_status: "not_authorized_for_permanent_production",
      created_at: "2026-07-18T12:00:00Z",
      completed_at: "2026-07-18T12:30:00Z",
    },
  ],
};

const ATTEMPTS_STUB = {
  notice: CANARY_NOTICE,
  product_notice: PRODUCT_NOTICE,
  response_notice: RESPONSE_NOTICE,
  attempts: Array.from({ length: 24 }, (_, i) => ({
    attempt_id: `erac-attempt-stub-${i + 1}`,
    canary_id: "erac-stub-1",
    task_id: `canary-task-stub-${i + 1}`,
    status: "completed",
    authority_outcome: "trial_authoritative_pass",
    completion_decision: "verified_pass",
    combined_outcome: "trial_authoritative_pass",
    provenance_decision: "verified",
    legacy_comparison: "authority_pass_legacy_pass",
    created_at: "2026-07-18T12:01:00Z",
  })),
};

const DISAGREEMENTS_STUB = {
  notice: CANARY_NOTICE,
  response_notice: RESPONSE_NOTICE,
  disagreements: [
    {
      disagreement_id: "eracdis-stub-1",
      canary_id: "erac-stub-1",
      attempt_id: "erac-attempt-stub-20",
      classification: "disagreement_authority_pass_legacy_fail",
      created_at: "2026-07-18T12:02:00Z",
    },
  ],
};

const INVARIANTS_STUB = {
  notice: CANARY_NOTICE,
  product_notice: PRODUCT_NOTICE,
  invariants: [
    {
      invariant_id: "eracinv-pre",
      canary_id: "erac-stub-1",
      phase: "pre",
      invariants: { xp_ledger_count: 1, skills_count: 0 },
      created_at: "2026-07-18T12:00:00Z",
    },
    {
      invariant_id: "eracinv-post",
      canary_id: "erac-stub-1",
      phase: "post",
      invariants: { xp_ledger_count: 1, skills_count: 0 },
      created_at: "2026-07-18T12:30:00Z",
    },
  ],
};

const CONSUMER_AUDIT_STUB = {
  notice: CANARY_NOTICE,
  product_notice: PRODUCT_NOTICE,
  audits: [
    {
      audit_id: "eracq-stub-1",
      canary_id: "erac-stub-1",
      consumer: "xp_ledger",
      decision: "skipped_canary",
      task_id: "canary-task-stub-1",
      attempt_id: "erac-attempt-stub-1",
      created_at: "2026-07-18T12:01:00Z",
    },
  ],
};

const DEPLOYMENT_CANDIDATES_STUB = {
  notice: CANARY_NOTICE,
  product_notice: PRODUCT_NOTICE,
  response_notice: RESPONSE_NOTICE,
  candidates: [
    {
      candidate_id: "erpdc-stub-1",
      canary_id: "erac-stub-1",
      trial_id: "erat-stub-1",
      readiness_id: "vgr-test-ready",
      production_candidate_id: "erpac-stub-1",
      candidate_status: "candidate_ready_for_limited_production",
      authority_status: "not_authorized_for_permanent_production",
      fingerprint: "fp-stub",
      created_at: "2026-07-18T12:30:00Z",
    },
  ],
};

const FORBIDDEN_CONTROL_PATTERNS = [
  /activate permanent production authority/i,
  /replace Task Evaluator/i,
  /award XP/i,
  /promote skill/i,
  /grant badge/i,
  /run Golden Eval/i,
  /evolve now/i,
  /ignore false pass/i,
  /ignore provenance/i,
  /rewrite task result/i,
];

async function stubEracApis(page: import("@playwright/test").Page) {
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

  await page.route("**/api/agent/exact-response-authority-canaries**", async (route) => {
    const url = route.request().url();
    if (url.includes("/consumer-audit")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(CONSUMER_AUDIT_STUB),
      });
      return;
    }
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
    if (/\/exact-response-authority-canaries\/[^/?]+$/.test(url.split("?")[0] ?? "")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(CANARY_STUB.canaries[0]),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(CANARY_STUB),
    });
  });

  await page.route("**/api/agent/exact-response-production-deployment-candidates**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(DEPLOYMENT_CANDIDATES_STUB),
    });
  });
}

test.describe("D-116 Exact Response Authority Canary", () => {
  test.beforeEach(async ({ page }) => {
    await stubEracApis(page);
  });

  test("panel renders notices and core canary metadata", async ({ page }) => {
    await page.goto("/provider-lab");
    const panel = page.getByTestId("erac-panel");
    await expect(panel).toBeVisible({ timeout: 20000 });
    await expect(page.getByRole("heading", { name: "Exact Response Authority Canary" })).toBeVisible();
    await expect(page.getByTestId("erac-notice")).toContainText(CANARY_NOTICE);
    await expect(page.getByTestId("erac-product-notice")).toContainText(PRODUCT_NOTICE);
    await expect(page.getByTestId("erac-response-notice")).toContainText(RESPONSE_NOTICE);
    await expect(page.getByTestId("erac-status")).toContainText("completed");
    await expect(page.getByTestId("erac-profile")).toContainText("exact_response_contract");
    await expect(page.getByTestId("erac-readiness")).toContainText("vgr-test-ready");
    await expect(page.getByTestId("erac-trial-source")).toContainText("erat-stub-1");
    await expect(page.getByTestId("erac-auth-scope")).toContainText("not enabled");
  });

  test("metrics and quarantine render", async ({ page }) => {
    await page.goto("/provider-lab");
    await expect(page.getByTestId("erac-tasks-completed")).toContainText("24 / 24", {
      timeout: 20000,
    });
    await expect(page.getByTestId("erac-kill-switch")).toContainText("armed");
    await expect(page.getByTestId("erac-auth-pass")).toContainText("24");
    await expect(page.getByTestId("erac-auth-fail")).toContainText("0");
    await expect(page.getByTestId("erac-provenance")).toContainText("1");
    await expect(page.getByTestId("erac-legacy-concordance")).toBeVisible();
    await expect(page.getByTestId("erac-truth-blocked")).toContainText("0");
    await expect(page.getByTestId("erac-quarantine")).toContainText("skipped_canary");
    await expect(page.getByTestId("erac-invariants")).toBeVisible();
    await expect(page.getByTestId("erac-terminal")).toContainText(
      "exact_response_authority_canary_validated",
    );
  });

  test("production authority not permanently enabled", async ({ page }) => {
    await page.goto("/provider-lab");
    await expect(page.getByTestId("erac-production-authority")).toContainText(
      "not_authorized_for_permanent_production",
      { timeout: 20000 },
    );
  });

  test("disable button hidden when canary not active", async ({ page }) => {
    await page.goto("/provider-lab");
    await expect(page.getByTestId("erac-panel")).toBeVisible({ timeout: 20000 });
    await expect(page.getByTestId("erac-disable-button")).toHaveCount(0);
  });

  test("no forbidden authority or reward controls", async ({ page }) => {
    await page.goto("/provider-lab");
    const panel = page.getByTestId("erac-panel");
    await expect(panel).toBeVisible({ timeout: 20000 });
    const text = await panel.innerText();
    for (const pattern of FORBIDDEN_CONTROL_PATTERNS) {
      expect(text).not.toMatch(pattern);
    }
    await expect(panel.locator('input[type="checkbox"]')).toHaveCount(0);
  });
});
