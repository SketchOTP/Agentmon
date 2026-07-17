"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type TaskOutcomeShadowCohortDetail,
  type TaskOutcomeShadowGovernanceDetail,
  fetchTaskOutcomeShadowCohorts,
  fetchTaskOutcomeShadowConcordance,
  fetchTaskOutcomeShadowDisagreements,
  fetchTaskOutcomeShadowGovernance,
} from "@/lib/api";

const SHADOW_ONLY_NOTICE =
  "Shadow verification does not change task outcomes, XP, badges, skills, Golden Eval, or evolution.";

const UNVERIFIED_NOTICE =
  "Unverified means objective proof is insufficient. It does not mean the task passed or failed.";

const VERIFICATION_STATES = [
  "verified_pass",
  "verified_fail",
  "unverified",
  "invalid_evidence",
  "verification_blocked",
] as const;

function formatPercent(value: number | undefined): string {
  if (value === undefined || Number.isNaN(value)) return "—";
  return `${Math.round(value * 1000) / 10}%`;
}

function formatCounts(counts: Record<string, number> | undefined): string {
  if (!counts || !Object.keys(counts).length) return "—";
  return Object.entries(counts)
    .map(([key, count]) => `${key}: ${count}`)
    .join("; ");
}

function formatCategoryBreakdown(
  byCategory: Record<string, Record<string, number>> | undefined,
  categoryDistribution: Record<string, unknown> | undefined,
): string {
  if (byCategory && Object.keys(byCategory).length) {
    return Object.entries(byCategory)
      .map(([category, counts]) => `${category} (${formatCounts(counts)})`)
      .join("; ");
  }
  if (categoryDistribution && Object.keys(categoryDistribution).length) {
    return Object.entries(categoryDistribution)
      .map(([category, value]) => `${category}: ${String(value)}`)
      .join("; ");
  }
  return "—";
}

function shadowSeverityExplanation(shadow: TaskOutcomeShadowGovernanceDetail): string {
  if (shadow.severity_explanation) return shadow.severity_explanation;
  const fromRecord = shadow.record?.severity_explanation;
  return typeof fromRecord === "string" ? fromRecord : "—";
}

function disagreementLine(shadow: TaskOutcomeShadowGovernanceDetail): string {
  const id = shadow.shadow_id ?? "—";
  const concordance = shadow.concordance_classification ?? "—";
  const tags = (shadow.high_severity_tags ?? []).join(", ") || "—";
  const explanation = shadowSeverityExplanation(shadow);
  const verification = shadow.verification_state ?? "—";
  const legacy = shadow.legacy_task_verdict ?? "—";
  return `${id} | ${concordance} | tags: ${tags} | ${explanation} | verification: ${verification} | legacy: ${legacy}`;
}

export default function TaskOutcomeShadowGovernancePanel() {
  const [shadows, setShadows] = useState<TaskOutcomeShadowGovernanceDetail[]>([]);
  const [cohorts, setCohorts] = useState<TaskOutcomeShadowCohortDetail[]>([]);
  const [concordanceShadows, setConcordanceShadows] = useState<TaskOutcomeShadowGovernanceDetail[]>([]);
  const [disagreements, setDisagreements] = useState<TaskOutcomeShadowGovernanceDetail[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [unverifiedNotice, setUnverifiedNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [governancePayload, cohortPayload, concordancePayload, disagreementPayload] =
        await Promise.all([
          fetchTaskOutcomeShadowGovernance({ limit: 5 }),
          fetchTaskOutcomeShadowCohorts({ limit: 3 }),
          fetchTaskOutcomeShadowConcordance({ limit: 10 }),
          fetchTaskOutcomeShadowDisagreements({ limit: 10 }),
        ]);
      setShadows(governancePayload.shadows);
      setCohorts(cohortPayload.cohorts);
      setConcordanceShadows(concordancePayload.shadows);
      setDisagreements(disagreementPayload.shadows);
      setNotice(governancePayload.notice ?? cohortPayload.notice ?? null);
      setUnverifiedNotice(
        governancePayload.unverified_notice ?? cohortPayload.unverified_notice ?? null,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load shadow governance");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latestShadow = shadows[0] ?? null;
  const latestCohort = cohorts[0] ?? null;
  const metrics = latestCohort?.metrics ?? {};
  const verificationState = String(latestShadow?.verification_state ?? "unverified");
  const coverageRate = metrics.coverage_rate ?? metrics.verifiable_coverage_rate;
  const concordanceCounts =
    metrics.concordance_counts ??
    concordanceShadows.reduce<Record<string, number>>((acc, shadow) => {
      const key = shadow.concordance_classification;
      if (key) acc[key] = (acc[key] ?? 0) + 1;
      return acc;
    }, {});
  const combinedTruthCounts =
    metrics.combined_truth_counts ??
    concordanceShadows.reduce<Record<string, number>>((acc, shadow) => {
      const key = shadow.combined_truth_state;
      if (key) acc[key] = (acc[key] ?? 0) + 1;
      return acc;
    }, {});
  const governanceCandidateCounts = metrics.governance_candidate_counts ?? {};

  return (
    <div
      className="task-outcome-shadow-governance-panel"
      data-testid="task-outcome-shadow-governance-panel"
    >
      <h2>Task Outcome Shadow Governance</h2>

      <p className="notice" data-testid="tosg-shadow-only-notice">
        {notice ?? SHADOW_ONLY_NOTICE}
      </p>
      <p className="notice" data-testid="tosg-unverified-notice">
        {unverifiedNotice ?? UNVERIFIED_NOTICE}
      </p>

      {loading ? <p className="muted">Loading shadow governance…</p> : null}
      {error ? <p className="error">{error}</p> : null}

      {!loading && !error && !latestShadow && !latestCohort ? (
        <p className="muted">No shadow governance records yet.</p>
      ) : null}

      {!loading && !error && (latestShadow || latestCohort) ? (
        <>
          <p className="muted">
            Governance effect: {latestShadow?.governance_effect ?? "shadow_only"} (read-only shadow
            lane)
          </p>

          <div className="tosg-terminal-states">
            {VERIFICATION_STATES.map((state) => (
              <span
                key={state}
                className={`tosg-state ${state === verificationState ? "tosg-state-active" : "tosg-state-inactive"}`}
                data-testid={`tosg-state-${state}`}
                aria-current={state === verificationState ? "true" : undefined}
              >
                {state.replace(/_/g, " ")}
              </span>
            ))}
          </div>

          <dl className="candidate-secondary">
            <div>
              <dt>Coverage rate</dt>
              <dd data-testid="tosg-coverage">{formatPercent(coverageRate)}</dd>
            </div>
            <div>
              <dt>Verified pass</dt>
              <dd data-testid="tosg-verified-pass">{metrics.verified_pass_count ?? "—"}</dd>
            </div>
            <div>
              <dt>Verified fail</dt>
              <dd data-testid="tosg-verified-fail">{metrics.verified_fail_count ?? "—"}</dd>
            </div>
            <div>
              <dt>Unverified</dt>
              <dd data-testid="tosg-unverified">{metrics.unverified_count ?? "—"}</dd>
            </div>
            <div>
              <dt>Invalid evidence</dt>
              <dd data-testid="tosg-invalid-evidence">{metrics.invalid_evidence_count ?? "—"}</dd>
            </div>
            <div>
              <dt>Verification blocked</dt>
              <dd data-testid="tosg-blocked">{metrics.verification_blocked_count ?? "—"}</dd>
            </div>
            <div>
              <dt>Legacy concordance</dt>
              <dd data-testid="tosg-legacy-concordance">{formatCounts(concordanceCounts)}</dd>
            </div>
            <div>
              <dt>Truth interaction</dt>
              <dd data-testid="tosg-truth-interaction">{formatCounts(combinedTruthCounts)}</dd>
            </div>
            <div>
              <dt>Category breakdown</dt>
              <dd data-testid="tosg-category-breakdown">
                {formatCategoryBreakdown(metrics.by_category, latestCohort?.category_distribution)}
              </dd>
            </div>
            <div>
              <dt>High-severity disagreements</dt>
              <dd data-testid="tosg-high-severity-disagreements">
                {disagreements.length
                  ? disagreements.map((shadow) => (
                      <div key={shadow.shadow_id ?? disagreementLine(shadow)}>
                        {disagreementLine(shadow)}
                      </div>
                    ))
                  : metrics.high_severity_tag_count ?? "—"}
              </dd>
            </div>
            <div>
              <dt>Terminal decision</dt>
              <dd data-testid="tosg-terminal-decision">
                {latestCohort?.terminal_decision ?? "—"}
              </dd>
            </div>
            <div>
              <dt>Future governance eligibility</dt>
              <dd data-testid="tosg-future-governance-eligibility">
                authority_status=shadow_only; candidates: {formatCounts(governanceCandidateCounts)}
              </dd>
            </div>
          </dl>
        </>
      ) : null}
    </div>
  );
}
