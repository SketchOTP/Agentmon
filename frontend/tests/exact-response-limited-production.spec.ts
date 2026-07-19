import { expect, test } from "@playwright/test";

const NOTICE =
  "Exact-response verification is the official completion authority only for eligible deterministic tasks in this bounded deployment.";

const PRODUCT_NOTICE =
  "XP, learning, skills, unknowns, badges, Golden Eval, evolution, and avatar consequences remain disabled for these tasks.";

const RESPONSE_NOTICE =
  "This completion decision is authoritative only within the bounded exact-response limited production deployment. It does not affect XP, skills, badges, Golden Eval, or evolution.";

const SAMPLE_NOTICE =
  "Stubbed activation probes prove deployment mechanics but do not count toward permanent-authority evidence.";

const DEPLOYMENT_STUB = {
  notice: NOTICE,
  product_notice: PRODUCT_NOTICE,
  response_notice: RESPONSE_NOTICE,
  deployments: [
    {
      deployment_id: "erpd-stub-1",
      request_id: "d117-exact-response-limited-production-1",
      profile: "exact_response_contract",
      profile_version: "1",
      readiness_id: "vgr-test-ready",
      trial_id: "erat-stub-1",
      canary_id: "erac-523b8fe7009172c5256426f0",
      production_candidate_id: "erpdc-stub-1",
      authorization_id: "erpdauth-stub",
      cohort_id: "exact-response-limited-production-activation-probe",
      status: "active",
      kill_switch_status: "armed",
      authority_scope: "limited_production_exact_response_only",
      production_authority: false,
      maximum_tasks: 100,
      maximum_duration_days: 14,
      expires_at: "2026-08-02T12:00:00Z",
      terminal_decision: "",
      metrics: {
        total_attempts: 0,
        maximum_tasks: 100,
        eligible_task_count: 4,
        ineligible_task_count: 2,
        natural_production_task_count: 0,
        stub_activation_probe_count: 4,
        ineligible_task_count: 2,
        activation_probe_count: 6,
        test_fixture_attempt_count: 0,
        tasks_remaining: 100,
        verified_pass_count: 2,
        verified_fail_count: 2,
        false_authoritative_pass_count: 0,
        false_authoritative_fail_count: 0,
        provenance_verified_count: 4,
        provenance_integrity_rate: 1,
        authority_legacy_agreement_count: 4,
        authority_legacy_disagreement_count: 0,
        unresolved_disagreement_count: 0,
        truth_blocked_count: 0,
        product_state_invariant_violation_count: 0,
      },
      authority_status: "not_authorized_for_unbounded_operation",
      created_at: "2026-07-18T22:00:00Z",
      completed_at: null,
    },
  ],
};

const TASKS_STUB = {
  notice: NOTICE,
  attempts: [
    {
      attempt_id: "erpd-attempt-plain-pass",
      deployment_id: "erpd-stub-1",
      completion_decision: "verified_pass",
      status: "completed",
    },
    {
      attempt_id: "erpd-attempt-plain-fail",
      deployment_id: "erpd-stub-1",
      completion_decision: "verified_fail",
      status: "completed",
    },
  ],
};

async function stubProductionApis(page: import("@playwright/test").Page) {
  let disabled = false;
  await page.route("**/api/agent/exact-response-production-deployments**", async (route) => {
    const url = route.request().url();
    const method = route.request().method();
    if (method === "POST" && url.includes("/disable")) {
      disabled = true;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...DEPLOYMENT_STUB.deployments[0],
          status: "killed",
          kill_switch_status: "triggered_operator",
          terminal_decision: "exact_response_limited_production_killed",
        }),
      });
      return;
    }
    if (url.includes("/tasks")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(TASKS_STUB),
      });
      return;
    }
    if (url.includes("/disagreements")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ disagreements: [] }),
      });
      return;
    }
    if (url.includes("/invariants")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          invariants: [{ invariant_id: "i1", phase: "pre", invariants: { xp_ledger_count: 1 } }],
        }),
      });
      return;
    }
    if (url.includes("/consumer-audit")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          audits: [
            {
              audit_id: "a1",
              deployment_id: "erpd-stub-1",
              consumer: "xp_ledger",
              decision: "withheld_exact_response_authority_deployment",
            },
          ],
        }),
      });
      return;
    }
    const deployments = disabled
      ? [
          {
            ...DEPLOYMENT_STUB.deployments[0],
            status: "killed",
            kill_switch_status: "triggered_operator",
            terminal_decision: "exact_response_limited_production_killed",
          },
        ]
      : DEPLOYMENT_STUB.deployments;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ...DEPLOYMENT_STUB, deployments }),
    });
  });

  await page.route("**/api/agent/exact-response-permanent-authority-candidates**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        candidates: [
          {
            candidate_id: "erpac-stub-1",
            deployment_id: "erpd-stub-1",
            candidate_status: "candidate_ready_for_permanent_completion_authority",
            authority_status: "not_authorized_for_unbounded_operation",
          },
        ],
        notice: NOTICE,
      }),
    });
  });
}

test.describe("D-117 Exact Response Production Authority", () => {
  test("renders production authority panel with bounds and hold language", async ({ page }) => {
    await stubProductionApis(page);
    await page.goto("/provider-lab");
    const panel = page.getByTestId("erpd-panel");
    await expect(panel).toBeVisible({ timeout: 20000 });
    await expect(page.getByRole("heading", { name: "Exact Response Production Authority" })).toBeVisible();
    await expect(panel.getByText(NOTICE, { exact: false })).toBeVisible();
    await expect(panel.getByText(PRODUCT_NOTICE, { exact: false })).toBeVisible();
    await expect(page.getByTestId("erpd-task-limit")).toContainText("100");
    await expect(page.getByTestId("erpd-task-limit")).toContainText("14");
    await expect(page.getByTestId("erpd-kill-switch")).toContainText("armed");
    await expect(page.getByTestId("erpd-sample-notice")).toContainText(SAMPLE_NOTICE);
    await expect(page.getByTestId("erpd-natural-sample")).toContainText("0 / 100");
    await expect(page.getByTestId("erpd-stub-probes")).toContainText("4");
    await expect(page.getByTestId("erpd-ineligible-probes")).toContainText("2");
    await expect(page.getByTestId("erpd-activation-probes")).toContainText("6");
    await expect(page.getByTestId("erpd-status")).toContainText("active");
    await expect(page.getByTestId("erpd-time-remaining")).toContainText("2026-08-02");
    await expect(page.getByTestId("erpd-terminal")).toContainText("—");
    await expect(page.getByTestId("erpd-production-authority")).toContainText(
      "not_authorized_for_unbounded_operation",
    );
    await expect(page.getByTestId("erpd-disable-button")).toBeVisible();
    await expect(page.getByText("make unbounded")).toHaveCount(0);
    await expect(page.getByText("enable XP")).toHaveCount(0);
    await expect(page.getByText("evolve now")).toHaveCount(0);
    await expect(page.getByText("count activation probes")).toHaveCount(0);
    await expect(page.getByText("make permanent")).toHaveCount(0);
  });

  test("disable control is one-way", async ({ page }) => {
    await stubProductionApis(page);
    await page.goto("/provider-lab");
    await expect(page.getByTestId("erpd-panel")).toBeVisible({ timeout: 20000 });
    await page.getByTestId("erpd-disable-button").click();
    await expect(page.getByTestId("erpd-status")).toContainText("killed");
  });
});
