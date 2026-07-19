import { expect, test } from "@playwright/test";

const defaultMasteryGovernance = {
  mastery_status: "",
  mastery_decision: "",
  mastery_decision_reason: "",
  evidence_count: 0,
  blocking_reasons: [] as string[],
  reviewed_at: null,
};

const defaultMasteryReadiness = {
  mastery_readiness_label: "",
  mastery_readiness_score: 0,
  mastery_readiness_reason: "",
  mastery_blocking_reasons: [] as string[],
  mastery_evidence_task_ids: [] as string[],
};

const defaultProbationTrial = {
  trial_status: "",
  trial_evidence_count: 0,
  undetermined_count: 0,
  hallucination_involvement: false,
  average_task_score: null,
  probation_decision: "",
  probation_decision_reason: "",
  evidence_task_ids: [] as string[],
  reviewed_at: null,
};

const mockMovesWithUsage = {
  agent_level: 1,
  slot_capacity: 4,
  total: 1,
  skills: [
    {
      id: "skill-1",
      name: "Checklist Move",
      purpose: "Run a checklist before answering.",
      domain: "general",
      status: "probation",
      trust_level: "untrusted",
      usage: {
        usage_count: 2,
        helped_count: 1,
        hurt_count: 0,
        irrelevant_count: 1,
        last_used_at: "2026-01-02T00:00:00Z",
        last_task_id: "task-abc-123",
      },
      readiness_label: "testing",
      readiness_reason: "2 uses, not enough evidence.",
      lifecycle_proposal: "continue_testing",
      lifecycle_proposal_reason: "Only 2 uses; minimum evidence not met.",
      allowed_lifecycle_actions: [],
      probation_trial: {
        ...defaultProbationTrial,
        trial_status: "collecting_evidence",
        trial_evidence_count: 2,
        evidence_task_ids: ["task-abc-123", "task-abc-456"],
      },
      ...defaultMasteryReadiness,
      mastery_governance: defaultMasteryGovernance,
    },
  ],
};

const mockMovesPromotionEligible = {
  agent_level: 1,
  slot_capacity: 4,
  total: 1,
  skills: [
    {
      id: "skill-promote",
      name: "Promotion Candidate",
      purpose: "Ready for promotion.",
      domain: "general",
      status: "probation",
      trust_level: "untrusted",
      usage: {
        usage_count: 7,
        helped_count: 6,
        hurt_count: 0,
        irrelevant_count: 0,
        last_used_at: "2026-01-02T00:00:00Z",
        last_task_id: "task-promote-1",
      },
      readiness_label: "reliable",
      readiness_reason: "7 uses, 6 helped, 0 hurt.",
      lifecycle_proposal: "candidate_for_promotion",
      lifecycle_proposal_reason: "7 uses, 6 helped, 0 hurt.",
      allowed_lifecycle_actions: ["promote_to_active"],
      probation_trial: {
        ...defaultProbationTrial,
        trial_status: "eligible_for_active_promotion",
        trial_evidence_count: 7,
        evidence_task_ids: ["task-promote-1"],
      },
      ...defaultMasteryReadiness,
      mastery_governance: defaultMasteryGovernance,
    },
  ],
};

const mockMovesEmptyUsage = {
  agent_level: 1,
  slot_capacity: 4,
  total: 1,
  skills: [
    {
      id: "skill-2",
      name: "Unused Move",
      purpose: "Not used in battle yet.",
      domain: "general",
      status: "probation",
      trust_level: "untrusted",
      usage: {
        usage_count: 0,
        helped_count: 0,
        hurt_count: 0,
        irrelevant_count: 0,
        last_used_at: null,
        last_task_id: null,
      },
      readiness_label: "unproven",
      readiness_reason: "No battle usage yet.",
      lifecycle_proposal: "keep_unproven",
      lifecycle_proposal_reason: "No battle usage yet.",
      allowed_lifecycle_actions: [],
      probation_trial: defaultProbationTrial,
      ...defaultMasteryReadiness,
      mastery_governance: defaultMasteryGovernance,
    },
  ],
};

test.describe("Moves page usage telemetry", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/api/moves/skillsmith-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillsmithProposalsEmpty),
      }),
    );
  });

  test("displays usage counts from API", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesWithUsage),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText("Checklist Move")).toBeVisible();
    await expect(page.locator(".move-usage-stat", { hasText: /^Uses/ })).toBeVisible();
    await expect(page.locator(".move-usage-stat", { hasText: /^Uses/ }).locator("strong", { hasText: "2" })).toBeVisible();
    await expect(page.locator(".move-usage-stat", { hasText: /^Helped/ })).toBeVisible();
    await expect(page.getByRole("link", { name: /task task-abc/ })).toBeVisible();
  });

  test("displays readiness label and reason from API", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...mockMovesWithUsage,
          skills: [
            {
              ...mockMovesWithUsage.skills[0],
              readiness_label: "reliable",
              readiness_reason: "8 uses, 7 helped, 0 hurt.",
            },
          ],
        }),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText("Readiness: Reliable")).toBeVisible();
    await expect(page.getByText("8 uses, 7 helped, 0 hurt.")).toBeVisible();
    await expect(page.getByText(/not mastery or rank/i)).toBeVisible();
  });

  test("displays lifecycle proposal and reason from API", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...mockMovesWithUsage,
          skills: [
            {
              ...mockMovesWithUsage.skills[0],
              lifecycle_proposal: "candidate_for_promotion",
              lifecycle_proposal_reason: "7 uses, 6 helped, 0 hurt.",
            },
          ],
        }),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText("Lifecycle proposal: Candidate For Promotion")).toBeVisible();
    await expect(page.getByText("7 uses, 6 helped, 0 hurt.")).toBeVisible();
  });

  test("renders empty usage state cleanly", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesEmptyUsage),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText("Unused Move")).toBeVisible();
    await expect(page.locator(".move-usage-empty")).toHaveText("No battle usage yet");
  });
});

test.describe("Moves page lifecycle operator actions", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/api/moves/skillsmith-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillsmithProposalsEmpty),
      }),
    );
  });

  test("renders allowed action buttons for eligible proposals", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesPromotionEligible),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByRole("button", { name: "Operator governance: promote to active" })).toBeVisible();
  });

  test("confirmation is required before mutation", async ({ page }) => {
    let actionCalls = 0;
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesPromotionEligible),
      }),
    );
    await page.route("**/api/moves/*/lifecycle-action", (route) => {
      actionCalls += 1;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          skill_id: "skill-promote",
          action: "promote_to_active",
          previous_status: "probation",
          new_status: "active",
          proposal_at_time: "candidate_for_promotion",
          reason: "7 uses, 6 helped, 0 hurt.",
        }),
      });
    });

    await page.goto("/moves");
    await page.getByRole("button", { name: "Operator governance: promote to active" }).click();
    await expect(page.getByRole("dialog", { name: "Confirm lifecycle action" })).toBeVisible();
    expect(actionCalls).toBe(0);
  });

  test("cancel does not mutate", async ({ page }) => {
    let actionCalls = 0;
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesPromotionEligible),
      }),
    );
    await page.route("**/api/moves/*/lifecycle-action", (route) => {
      actionCalls += 1;
      return route.continue();
    });

    await page.goto("/moves");
    await page.getByRole("button", { name: "Operator governance: promote to active" }).click();
    await page.getByRole("button", { name: "Cancel" }).click();
    await expect(page.getByRole("dialog", { name: "Confirm lifecycle action" })).not.toBeVisible();
    expect(actionCalls).toBe(0);
  });

  test("confirm triggers action and refetch", async ({ page }) => {
    let movesCalls = 0;
    let actionCalls = 0;
    await page.route("**/api/moves", (route) => {
      movesCalls += 1;
      const body =
        movesCalls === 1
          ? mockMovesPromotionEligible
          : {
              ...mockMovesPromotionEligible,
              skills: [
                {
                  ...mockMovesPromotionEligible.skills[0],
                  status: "active",
                  lifecycle_proposal: "continue_testing",
                  lifecycle_proposal_reason: "Only 1 uses; minimum evidence not met.",
                  allowed_lifecycle_actions: [],
                },
              ],
            };
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(body),
      });
    });
    await page.route("**/api/moves/*/lifecycle-action", (route) => {
      actionCalls += 1;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          skill_id: "skill-promote",
          action: "promote_to_active",
          previous_status: "probation",
          new_status: "active",
          proposal_at_time: "candidate_for_promotion",
          reason: "7 uses, 6 helped, 0 hurt.",
        }),
      });
    });

    await page.goto("/moves");
    await page.getByRole("button", { name: "Operator governance: promote to active" }).click();
    await page.getByRole("button", { name: "Confirm" }).click();
    await expect(page.locator(".move-status-badge", { hasText: "active" })).toBeVisible();
    expect(actionCalls).toBe(1);
    expect(movesCalls).toBeGreaterThanOrEqual(2);
  });

  test("no automatic action on page load", async ({ page }) => {
    let actionCalls = 0;
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesPromotionEligible),
      }),
    );
    await page.route("**/api/moves/*/lifecycle-action", (route) => {
      actionCalls += 1;
      return route.continue();
    });

    await page.goto("/moves");
    await expect(page.getByText("Promotion Candidate")).toBeVisible();
    expect(actionCalls).toBe(0);
  });
});

const mockSkillsmithProposalsEmpty = { proposals: [], total: 0 };

const mockSkillsmithProposals = {
  proposals: [
    {
      id: "proposal-1",
      name: "Debug failing pytest with focused traceback triage",
      purpose: "Reusable procedure for diagnosing pytest failures from tracebacks.",
      domain: "Debugging",
      procedure: "1. Identify failing test. 2. Read assertion/error.",
      status: "proposed",
      evidence_task_ids: ["task-a", "task-b", "task-c"],
      evidence_task_count: 3,
      confidence: 0.72,
      proposal_reason: "Similar debugging pattern succeeded in 3 passed battles.",
      duplicate_risk: "low",
      safety_notes: "Declarative procedure only; no shell execution permission.",
      duplicate_verdict: "",
      evaluation_verdict: "",
      librarian_decision: "",
      librarian_reason: "",
      governance_evaluated_at: null,
    },
  ],
  total: 1,
};

const mockSkillsmithGovernedProbation = {
  proposals: [
    {
      id: "proposal-probation",
      name: "Debug failing pytest with focused traceback triage",
      purpose: "Reusable procedure for diagnosing pytest failures from tracebacks.",
      domain: "Debugging",
      procedure: "1. Identify failing test. 2. Read assertion/error.",
      status: "probation",
      evidence_task_ids: ["task-a", "task-b"],
      evidence_task_count: 2,
      confidence: 0.72,
      proposal_reason: "Similar debugging pattern succeeded in 2 passed battles.",
      duplicate_risk: "low",
      safety_notes: "Declarative procedure only; no shell execution permission.",
      duplicate_verdict: "none",
      evaluation_verdict: "approve_for_probation",
      librarian_decision: "promote_to_probation",
      librarian_reason: "Procedure is repeatable, evidence-backed, and declarative.",
      governance_evaluated_at: "2026-07-10T14:00:00.000Z",
    },
  ],
  total: 1,
};

const mockSkillsmithRejected = {
  proposals: [
    {
      id: "proposal-rejected",
      name: "Duplicate debug move",
      purpose: "Reusable debugging procedure.",
      domain: "Debugging",
      procedure: "1. Debug.",
      status: "rejected",
      evidence_task_ids: ["task-a", "task-b"],
      evidence_task_count: 2,
      confidence: 0.6,
      proposal_reason: "Learned pattern.",
      duplicate_risk: "high",
      safety_notes: "Declarative only.",
      duplicate_verdict: "likely_duplicate",
      evaluation_verdict: "approve_for_probation",
      librarian_decision: "reject_duplicate",
      librarian_reason: "Exact name match with existing move.",
      governance_evaluated_at: "2026-07-10T14:05:00.000Z",
    },
  ],
  total: 1,
};

test.describe("Moves page Skillsmith proposals", () => {
  test("shows Skillsmith proposals separately from equipped moves", async ({ page }) => {
    await page.route("**/api/moves/skillsmith-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillsmithProposals),
      }),
    );
    await page.route("**/api/moves", (route) => {
      const url = route.request().url();
      if (url.includes("/skillsmith-proposals")) {
        return route.continue();
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesWithUsage),
      });
    });

    await page.goto("/moves");
    await expect(page.getByRole("heading", { name: "Skillsmith proposals" })).toBeVisible();
    await expect(page.getByText("Debug failing pytest with focused traceback triage")).toBeVisible();
    await expect(page.getByText("Checklist Move")).toBeVisible();
  });

  test("proposal shows evidence reason and duplicate risk", async ({ page }) => {
    await page.route("**/api/moves/skillsmith-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillsmithProposals),
      }),
    );
    await page.route("**/api/moves", (route) => {
      const url = route.request().url();
      if (url.includes("/skillsmith-proposals")) {
        return route.continue();
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesWithUsage),
      });
    });

    await page.goto("/moves");
    await expect(page.getByText("Similar debugging pattern succeeded in 3 passed battles.")).toBeVisible();
    await expect(page.getByText("Duplicate risk: low")).toBeVisible();
    await expect(page.locator(".skillsmith-evidence-count")).toBeVisible();
    await expect(page.getByText("72%")).toBeVisible();
  });

  test("proposal is not shown as active or mastered", async ({ page }) => {
    await page.route("**/api/moves/skillsmith-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillsmithProposals),
      }),
    );
    await page.route("**/api/moves", (route) => {
      const url = route.request().url();
      if (url.includes("/skillsmith-proposals")) {
        return route.continue();
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesWithUsage),
      });
    });

    await page.goto("/moves");
    const proposalCard = page.locator(".skillsmith-proposal-card");
    await expect(proposalCard.getByText("proposed")).toBeVisible();
    await expect(proposalCard.getByText("active")).not.toBeVisible();
    await expect(proposalCard.getByText("mastered")).not.toBeVisible();
  });

  test("shows governance result fields after autonomous scan", async ({ page }) => {
    await page.route("**/api/moves/skillsmith-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillsmithGovernedProbation),
      }),
    );
    await page.route("**/api/moves", (route) => {
      const url = route.request().url();
      if (url.includes("/skillsmith-proposals")) {
        return route.continue();
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesWithUsage),
      });
    });

    await page.goto("/moves");
    await expect(page.getByText("Duplicate audit:")).toBeVisible();
    await expect(page.getByText("Evaluator:")).toBeVisible();
    await expect(page.getByText("Librarian:")).toBeVisible();
    await expect(
      page.getByText("Procedure is repeatable, evidence-backed, and declarative."),
    ).toBeVisible();
    await expect(page.getByText(/Governed/)).toBeVisible();
  });

  test("probation proposal is visually distinct from active equipped move", async ({
    page,
  }) => {
    await page.route("**/api/moves/skillsmith-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillsmithGovernedProbation),
      }),
    );
    await page.route("**/api/moves", (route) => {
      const url = route.request().url();
      if (url.includes("/skillsmith-proposals")) {
        return route.continue();
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesWithUsage),
      });
    });

    await page.goto("/moves");
    await expect(page.locator(".skillsmith-proposal-probation")).toBeVisible();
    await expect(page.locator(".skillsmith-status-probation")).toBeVisible();
  });

  test("rejected proposal is not shown as usable move", async ({ page }) => {
    await page.route("**/api/moves/skillsmith-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillsmithRejected),
      }),
    );
    await page.route("**/api/moves", (route) => {
      const url = route.request().url();
      if (url.includes("/skillsmith-proposals")) {
        return route.continue();
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesWithUsage),
      });
    });

    await page.goto("/moves");
    await expect(page.getByText("Not usable — rejected by governance.")).toBeVisible();
    await expect(page.locator(".skillsmith-proposal-rejected")).toBeVisible();
  });

  test("governance UI does not require operator approval button", async ({ page }) => {
    await page.route("**/api/moves/skillsmith-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillsmithGovernedProbation),
      }),
    );
    await page.route("**/api/moves", (route) => {
      const url = route.request().url();
      if (url.includes("/skillsmith-proposals")) {
        return route.continue();
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesWithUsage),
      });
    });

    await page.goto("/moves");
    await expect(page.getByText(/operator review is override only/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /approve proposal/i })).toHaveCount(0);
  });
});

const mockMovesActiveFromProbation = {
  agent_level: 1,
  slot_capacity: 4,
  total: 1,
  skills: [
    {
      id: "skill-active",
      name: "Promoted Move",
      purpose: "Graduated from probation trial.",
      domain: "general",
      status: "active",
      trust_level: "untrusted",
      usage: {
        usage_count: 7,
        helped_count: 6,
        hurt_count: 0,
        irrelevant_count: 0,
        last_used_at: "2026-01-02T00:00:00Z",
        last_task_id: "task-active-1",
      },
      readiness_label: "reliable",
      readiness_reason: "7 uses, 6 helped, 0 hurt.",
      lifecycle_proposal: "continue_testing",
      lifecycle_proposal_reason: "Active move — not mastery.",
      allowed_lifecycle_actions: [],
      probation_trial: {
        ...defaultProbationTrial,
        trial_status: "eligible_for_active_promotion",
        trial_evidence_count: 7,
        probation_decision: "promote_to_active",
        probation_decision_reason: "7 probation uses, 6 helped, 0 hurt.",
        evidence_task_ids: ["task-active-1"],
        reviewed_at: "2026-07-10T15:00:00.000Z",
      },
      mastery_readiness_label: "developing",
      mastery_readiness_score: 0.62,
      mastery_readiness_reason: "7 uses, 6 autonomous helped, 0 hurt, 0 irrelevant.",
      mastery_blocking_reasons: [],
      mastery_evidence_task_ids: ["task-active-1"],
      mastery_governance: defaultMasteryGovernance,
    },
  ],
};

const mockMovesContinueProbation = {
  ...mockMovesWithUsage,
  skills: [
    {
      ...mockMovesWithUsage.skills[0],
      probation_trial: {
        ...defaultProbationTrial,
        trial_status: "collecting_evidence",
        trial_evidence_count: 2,
        probation_decision: "continue_probation",
        probation_decision_reason: "Only 2 probation uses; minimum 5 required.",
        evidence_task_ids: ["task-abc-123"],
        reviewed_at: "2026-07-10T15:00:00.000Z",
      },
    },
  ],
};

const mockMovesRejectedProbation = {
  agent_level: 1,
  slot_capacity: 4,
  total: 1,
  skills: [
    {
      id: "skill-rejected",
      name: "Rejected Trial Move",
      purpose: "Failed probation.",
      domain: "general",
      status: "rejected",
      trust_level: "untrusted",
      usage: {
        usage_count: 4,
        helped_count: 1,
        hurt_count: 2,
        irrelevant_count: 1,
        last_used_at: "2026-01-02T00:00:00Z",
        last_task_id: "task-rej-1",
      },
      readiness_label: "harmful",
      readiness_reason: "Repeated hurt outcomes.",
      lifecycle_proposal: "candidate_for_quarantine",
      lifecycle_proposal_reason: "4 uses, 2 hurt outcomes.",
      allowed_lifecycle_actions: [],
      probation_trial: {
        ...defaultProbationTrial,
        trial_status: "harmful_trial",
        trial_evidence_count: 4,
        probation_decision: "quarantine_from_probation",
        probation_decision_reason: "Repeated hurt outcomes during probation trial.",
        evidence_task_ids: ["task-rej-1"],
        reviewed_at: "2026-07-10T15:00:00.000Z",
      },
      ...defaultMasteryReadiness,
      mastery_governance: defaultMasteryGovernance,
    },
  ],
};

const mockMovesMasteryReadiness = {
  agent_level: 1,
  slot_capacity: 4,
  total: 1,
  skills: [
    {
      id: "skill-mastery",
      name: "Mastery Candidate",
      purpose: "Strong autonomous evidence.",
      domain: "general",
      status: "active",
      trust_level: "untrusted",
      usage: {
        usage_count: 8,
        helped_count: 8,
        hurt_count: 0,
        irrelevant_count: 0,
        last_used_at: "2026-01-02T00:00:00Z",
        last_task_id: "task-mastery-1",
      },
      readiness_label: "reliable",
      readiness_reason: "8 uses, 7 helped, 0 hurt.",
      lifecycle_proposal: "continue_testing",
      lifecycle_proposal_reason: "Active move — not mastery.",
      allowed_lifecycle_actions: [],
      probation_trial: defaultProbationTrial,
      mastery_readiness_label: "near_mastery",
      mastery_readiness_score: 0.84,
      mastery_readiness_reason: "8 uses, 8 helped (8 autonomous), 0 hurt, no hallucination involvement.",
      mastery_blocking_reasons: [],
      mastery_evidence_task_ids: ["task-mastery-1", "task-mastery-2"],
      mastery_governance: {
        ...defaultMasteryGovernance,
        mastery_status: "Active",
        mastery_decision: "needs_more_evidence",
        mastery_decision_reason: "Awaiting autonomous mastery review.",
        evidence_count: 8,
      },
    },
  ],
};

const mockMovesMasteredGovernance = {
  agent_level: 1,
  slot_capacity: 4,
  total: 1,
  skills: [
    {
      id: "skill-mastered",
      name: "Mastered Move",
      purpose: "Governed mastery promotion.",
      domain: "general",
      status: "mastered",
      trust_level: "untrusted",
      usage: {
        usage_count: 8,
        helped_count: 8,
        hurt_count: 0,
        irrelevant_count: 0,
        last_used_at: "2026-01-02T00:00:00Z",
        last_task_id: "task-mastered-1",
      },
      readiness_label: "reliable",
      readiness_reason: "8 uses, 8 helped, 0 hurt.",
      lifecycle_proposal: "continue_testing",
      lifecycle_proposal_reason: "Mastered move.",
      allowed_lifecycle_actions: [],
      probation_trial: defaultProbationTrial,
      mastery_readiness_label: "",
      mastery_readiness_score: 0,
      mastery_readiness_reason: "",
      mastery_blocking_reasons: [],
      mastery_evidence_task_ids: [],
      mastery_governance: {
        ...defaultMasteryGovernance,
        mastery_status: "Mastered",
        mastery_decision: "promote_to_mastered",
        mastery_decision_reason: "Near mastery with 8 distinct task evidence rows.",
        evidence_count: 8,
        reviewed_at: "2026-07-10T16:00:00.000Z",
      },
      mastery_xp_awarded: true,
      mastery_xp_delta: 100,
    },
  ],
};

const mockMovesBlockedMastery = {
  agent_level: 1,
  slot_capacity: 4,
  total: 1,
  skills: [
    {
      id: "skill-blocked",
      name: "Blocked Mastery Move",
      purpose: "Anti-gaming block.",
      domain: "general",
      status: "active",
      trust_level: "untrusted",
      usage: {
        usage_count: 8,
        helped_count: 4,
        hurt_count: 4,
        irrelevant_count: 0,
        last_used_at: "2026-01-02T00:00:00Z",
        last_task_id: "task-blocked-1",
      },
      readiness_label: "harmful",
      readiness_reason: "Repeated hurt outcomes.",
      lifecycle_proposal: "continue_testing",
      lifecycle_proposal_reason: "Active move.",
      allowed_lifecycle_actions: [],
      probation_trial: defaultProbationTrial,
      mastery_readiness_label: "blocked",
      mastery_readiness_score: 0.2,
      mastery_readiness_reason: "8 uses, 4 autonomous helped, 4 hurt; blocked by anti-gaming checks.",
      mastery_blocking_reasons: ["Repeated hurt outcomes (4 hurt)."],
      mastery_evidence_task_ids: ["task-blocked-1"],
      mastery_governance: {
        ...defaultMasteryGovernance,
        mastery_status: "Active",
        mastery_decision: "block_mastery",
        mastery_decision_reason: "Repeated hurt outcomes (4 hurt).",
        evidence_count: 8,
        blocking_reasons: ["Repeated hurt outcomes (4 hurt)."],
        reviewed_at: "2026-07-10T16:05:00.000Z",
      },
    },
  ],
};

test.describe("Moves page probation trial visibility", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/api/moves/skillsmith-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillsmithProposalsEmpty),
      }),
    );
  });

  test("shows probation trial evidence on equipped move", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesWithUsage),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText("Trial: Collecting Evidence")).toBeVisible();
    await expect(page.locator(".move-probation-trial-meta")).toBeVisible();
    await expect(page.locator(".move-probation-trial-evidence")).toContainText("task-abc");
  });

  test("active promotion shown as active not mastered", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesActiveFromProbation),
      }),
    );

    await page.goto("/moves");
    await expect(page.locator(".move-status-badge", { hasText: "active" })).toBeVisible();
    await expect(page.getByText(/not mastered/i)).toBeVisible();
    await expect(page.locator(".move-status-badge", { hasText: "mastered" })).toHaveCount(0);
  });

  test("continue probation state is visible", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesContinueProbation),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText("Decision Continue Probation")).toBeVisible();
    await expect(page.getByText(/minimum 5 required/i)).toBeVisible();
  });

  test("rejected probation state is not shown as usable", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesRejectedProbation),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText("Not usable — rejected from probation trial.")).toBeVisible();
    await expect(page.locator(".move-status-badge", { hasText: "rejected" })).toBeVisible();
  });
});

test.describe("Moves page mastery readiness visibility", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/api/moves/skillsmith-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillsmithProposalsEmpty),
      }),
    );
  });

  test("shows mastery readiness label and reason for active moves", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesMasteryReadiness),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText("Mastery readiness: Near Mastery")).toBeVisible();
    await expect(page.getByText(/8 uses, 8 helped/i)).toBeVisible();
  });

  test("does not show mastered status or promotion button", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesMasteryReadiness),
      }),
    );

    await page.goto("/moves");
    await expect(page.locator(".move-status-badge", { hasText: "mastered" })).toHaveCount(0);
    await expect(page.getByText(/Mastery achieved/i)).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Promote to mastered/i })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /approve mastery/i })).toHaveCount(0);
  });
});

test.describe("Moves page mastery governance visibility", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/api/moves/skillsmith-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillsmithProposalsEmpty),
      }),
    );
  });

  test("shows mastered status for mastered moves", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesMasteredGovernance),
      }),
    );

    await page.goto("/moves");
    await expect(page.locator(".move-status-badge", { hasText: "mastered" })).toBeVisible();
    await expect(page.getByText("Mastery status: Mastered")).toBeVisible();
    await expect(page.getByText("Decision Promoted")).toBeVisible();
    await expect(page.getByText(/Evidence/)).toBeVisible();
    await expect(page.getByText(/Mastery XP:/)).toBeVisible();
    await expect(page.getByText(/\+100/)).toBeVisible();
    await expect(page.locator(".move-status-badge", { hasText: "mastered" })).toBeVisible();
  });

  test("shows blocked and needs-more-evidence decisions", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesBlockedMastery),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText("Decision Blocked")).toBeVisible();
    await expect(page.locator(".move-mastery-governance-reason")).toContainText(
      "Repeated hurt outcomes (4 hurt)",
    );
  });

  test("governance UI does not require operator approval", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesMasteredGovernance),
      }),
    );

    await page.goto("/moves");
    await expect(page.getByText(/operator approval is override only/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /approve mastery/i })).toHaveCount(0);
  });

  test("shows mastery XP without evolution or avatar unlock messaging", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMovesMasteredGovernance),
      }),
    );

    await page.goto("/moves");
    const governance = page.locator(".move-mastery-governance-block");
    await expect(governance.getByText(/Mastery XP:/)).toBeVisible();
    await expect(governance.getByText(/no evolution or avatar changes/i)).toBeVisible();
    await expect(page.getByText(/evolution unlocked/i)).toHaveCount(0);
    await expect(page.getByText(/badge unlock/i)).toHaveCount(0);
  });
});
