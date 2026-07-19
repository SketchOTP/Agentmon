import { expect, test } from "@playwright/test";

const VERIFICATION_LIST_STUB = {
  notice:
    "Evidence-producing task verification replaces model-based Task Evaluator judgment. " +
    "Historical D-105–D-111 corpora and outcomes remain immutable. " +
    "Unverified means the system lacks sufficient objective proof. " +
    "It does not mean the task definitely passed or failed. " +
    "Model-only evaluator decisions are not authoritative verification evidence.",
  verifications: [
    {
      verification_id: "tv-stub-001",
      attempt_id: "attempt-d112-1",
      plan_id: "tvp-stub-plan",
      terminal_state: "verified_pass",
      coverage: "fully_verifiable",
      aggregation_service_version: "task-verification-aggregation-v1",
      reasons: ["all_critical_required_pass"],
      research_line_status: "closed_no_transferable_candidate",
      research_line_closure: {
        status: "closed_no_transferable_candidate",
        line: "model_based_task_evaluator",
        historical_evidence_immutable: true,
      },
      plan: {
        plan_id: "tvp-stub-plan",
        plan_fingerprint: "abc123stub",
        compiler_version: "task-verification-plan-v1",
        plan_valid: true,
        requirement_count: 2,
        unsupported_count: 1,
        requirements: [
          {
            requirement_id: "tvr-rc-output_mode",
            verification_mode: "response_contract",
            verifier_id: "response-contract-verifier-v1",
            criticality: "required",
            status: "supports_pass",
          },
          {
            requirement_id: "tvr-art-presence-00",
            verification_mode: "artifact_presence",
            verifier_id: "artifact-presence-verifier-v1",
            criticality: "required",
            status: "supports_pass",
          },
        ],
        unsupported_requirements: [
          {
            reason: "subjective_or_unstructured_criterion",
            verification_mode: "manual_only",
            criterion_text: "Explain your reasoning comprehensively.",
          },
        ],
      },
      adapters: [
        {
          adapter_id: "response-contract-verifier-v1",
          adapter_version: "1",
          supported_modes: ["response_contract"],
        },
        {
          adapter_id: "artifact-presence-verifier-v1",
          adapter_version: "1",
          supported_modes: ["artifact_presence"],
        },
      ],
      evidence_bundle: {
        bundle_id: "TaskVerificationEvidenceBundle@1",
        bundle_fingerprint: "bundle-fp-stub",
        attempt_id: "attempt-d112-1",
        evidence_count: 2,
        freshness: "fresh",
        bundle_status: "complete",
      },
      verified_requirements: [
        {
          requirement_id: "tvr-rc-output_mode",
          verification_mode: "response_contract",
          criticality: "required",
          status: "supports_pass",
        },
        {
          requirement_id: "tvr-art-presence-00",
          verification_mode: "artifact_presence",
          criticality: "required",
          status: "supports_pass",
        },
      ],
      failed_requirements: [],
      unsupported_requirements: [
        {
          reason: "subjective_or_unstructured_criterion",
          verification_mode: "manual_only",
        },
      ],
      created_at: "2026-07-17T14:00:00Z",
      completed_at: "2026-07-17T14:01:00Z",
    },
  ],
};

async function stubProviderLabAndVerification(page: import("@playwright/test").Page) {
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
      body: JSON.stringify(VERIFICATION_LIST_STUB),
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

test.describe("Task Verification panel", () => {
  test("renders panel, coverage, requirements, adapters, freshness, terminal state, research line", async ({
    page,
  }) => {
    await stubProviderLabAndVerification(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("task-verification-section");
    await expect(section).toBeVisible();
    await expect(page.getByTestId("task-verification-panel")).toBeVisible();

    await expect(page.getByTestId("tv-unverified-explanation")).toContainText(
      "Unverified means the system lacks sufficient objective proof",
    );
    await expect(page.getByTestId("tv-unverified-explanation")).toContainText(
      "It does not mean the task definitely passed or failed",
    );
    await expect(page.getByTestId("tv-model-only-warning")).toContainText(
      "Model-only evaluator decisions are not authoritative verification evidence",
    );

    await expect(page.getByTestId("tv-coverage")).toHaveText("fully_verifiable");
    await expect(page.getByTestId("tv-plan-summary")).toContainText("tvp-stub-plan");
    await expect(page.getByTestId("tv-plan-requirements")).toContainText("response_contract");
    await expect(page.getByTestId("tv-verifier-adapters")).toContainText(
      "response-contract-verifier-v1@1",
    );
    await expect(page.getByTestId("tv-evidence-freshness")).toContainText("fresh");
    await expect(page.getByTestId("tv-evidence-bundle")).toContainText("bundle-fp-stub");
    await expect(page.getByTestId("tv-verified-requirements")).toContainText("tvr-rc-output_mode");
    await expect(page.getByTestId("tv-failed-requirements")).toHaveText("—");
    await expect(page.getByTestId("tv-unsupported-requirements")).toContainText("manual_only");
    await expect(page.getByTestId("tv-final-state")).toHaveText("verified pass");
    await expect(page.getByTestId("tv-research-line-status")).toHaveText(
      "closed_no_transferable_candidate",
    );

    await expect(page.getByTestId("tv-state-verified_pass")).toHaveAttribute("aria-current", "true");
    await expect(page.getByTestId("tv-state-verified_fail")).not.toHaveAttribute("aria-current");
    await expect(page.getByTestId("tv-state-unverified")).not.toHaveAttribute("aria-current");
    await expect(page.getByTestId("tv-state-invalid_evidence")).not.toHaveAttribute("aria-current");
    await expect(page.getByTestId("tv-state-verification_blocked")).not.toHaveAttribute(
      "aria-current",
    );
  });

  test("forbidden controls are absent from panel HTML", async ({ page }) => {
    await stubProviderLabAndVerification(page);
    await page.goto("/provider-lab");

    const section = page.getByTestId("task-verification-section");
    await expect(section).toBeVisible();

    const panelHtml = await page.getByTestId("task-verification-panel").innerHTML();
    const forbidden = [
      /mark verified/i,
      /count unverified as pass/i,
      /ignore failed evidence/i,
      /edit verifier result/i,
      /replace evidence/i,
      /reuse stale evidence/i,
      /award xp/i,
      /grant badge/i,
      /run golden eval/i,
      /evolve now/i,
    ];

    for (const pattern of forbidden) {
      await expect(section.getByRole("button", { name: pattern })).toHaveCount(0);
      expect(panelHtml).not.toMatch(pattern);
    }
  });
});
