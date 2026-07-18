"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type VerificationGovernanceProfileDetail,
  type VerificationGovernanceReadinessCohortDetail,
  type VerificationGovernanceReadinessDetail,
  fetchVerificationGovernanceProfiles,
  fetchVerificationGovernanceReadiness,
  fetchVerificationGovernanceReadinessCohorts,
} from "@/lib/api";

const CATEGORY_SCOPED_NOTICE =
  "Readiness is category-scoped and does not change current task outcomes or rewards.";

const POSITIVE_NEGATIVE_NOTICE =
  "A profile may be ready to prove specific failures without being ready to prove complete success.";

function formatCounts(counts: Record<string, unknown> | undefined): string {
  if (!counts || !Object.keys(counts).length) return "—";
  return Object.entries(counts)
    .map(([key, value]) => `${key}: ${String(value)}`)
    .join("; ");
}

function adapterReliability(metrics: VerificationGovernanceReadinessDetail["metrics"]): string {
  if (!metrics) return "—";
  const inv = Number(metrics.adapter_invocation_count ?? 0);
  const ok = Number(metrics.adapter_success_count ?? 0);
  const blocked = Number(metrics.adapter_blocked_count ?? 0);
  const invalid = Number(metrics.adapter_invalid_count ?? 0);
  return `invoked ${inv}; success ${ok}; blocked ${blocked}; invalid ${invalid}`;
}

export default function VerificationGovernanceReadinessPanel() {
  const [profiles, setProfiles] = useState<VerificationGovernanceProfileDetail[]>([]);
  const [readiness, setReadiness] = useState<VerificationGovernanceReadinessDetail[]>([]);
  const [cohorts, setCohorts] = useState<VerificationGovernanceReadinessCohortDetail[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [positiveNegativeNotice, setPositiveNegativeNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [profilePayload, readinessPayload, cohortPayload] = await Promise.all([
        fetchVerificationGovernanceProfiles(),
        fetchVerificationGovernanceReadiness({ limit: 12 }),
        fetchVerificationGovernanceReadinessCohorts({ limit: 3 }),
      ]);
      setProfiles(profilePayload.profiles ?? []);
      setReadiness(readinessPayload.readiness ?? []);
      setCohorts(cohortPayload.cohorts ?? []);
      setNotice(
        readinessPayload.notice ??
          cohortPayload.notice ??
          profilePayload.notice ??
          CATEGORY_SCOPED_NOTICE,
      );
      setPositiveNegativeNotice(
        readinessPayload.positive_negative_notice ??
          cohortPayload.positive_negative_notice ??
          POSITIVE_NEGATIVE_NOTICE,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load verification governance readiness");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latestCohort = cohorts[0] ?? null;

  return (
    <div
      className="verification-governance-readiness-panel"
      data-testid="verification-governance-readiness-panel"
    >
      <h2>Verification Governance Readiness</h2>
      <p data-testid="vgr-category-scoped-warning">{notice ?? CATEGORY_SCOPED_NOTICE}</p>
      <p data-testid="vgr-positive-negative-notice">
        {positiveNegativeNotice ?? POSITIVE_NEGATIVE_NOTICE}
      </p>

      {loading ? <p className="muted">Loading readiness…</p> : null}
      {error ? (
        <p className="error" data-testid="vgr-error">
          {error}
        </p>
      ) : null}

      {latestCohort ? (
        <p data-testid="vgr-terminal-decision">
          Latest cohort terminal: {latestCohort.terminal_decision ?? "—"} | profile distribution:{" "}
          {formatCounts(latestCohort.profile_distribution as Record<string, unknown> | undefined)}
        </p>
      ) : (
        <p data-testid="vgr-terminal-decision" className="muted">
          No readiness cohort yet.
        </p>
      )}

      <h3>Profiles</h3>
      {profiles.length === 0 ? (
        <p className="muted" data-testid="vgr-profiles-empty">
          No profiles loaded.
        </p>
      ) : (
        <ul data-testid="vgr-profiles-list">
          {profiles.map((profile) => (
            <li key={profile.profile_id} data-testid={`vgr-profile-${profile.profile_id}`}>
              {profile.profile_id} — {profile.description ?? ""}
            </li>
          ))}
        </ul>
      )}

      <h3>Per-profile readiness</h3>
      {readiness.length === 0 ? (
        <p className="muted" data-testid="vgr-readiness-empty">
          No readiness recommendations yet.
        </p>
      ) : (
        <ul data-testid="vgr-readiness-list">
          {readiness.map((row) => {
            const metrics = row.metrics ?? {};
            const disagreements = row.high_severity_disagreements ?? [];
            return (
              <li
                key={row.readiness_id}
                data-testid={`vgr-readiness-${row.profile_id ?? row.readiness_id}`}
              >
                <div data-testid={`vgr-profile-id-${row.profile_id}`}>Profile: {row.profile_id}</div>
                <div data-testid={`vgr-eligible-${row.profile_id}`}>
                  Eligible attempts: {String(metrics.eligible_attempts ?? 0)}
                </div>
                <div data-testid={`vgr-pass-fail-${row.profile_id}`}>
                  Verified pass/fail: {String(metrics.verified_passes ?? 0)} /{" "}
                  {String(metrics.verified_failures ?? 0)}
                </div>
                <div data-testid={`vgr-coverage-${row.profile_id}`}>
                  Coverage (fully verifiable rate): {String(metrics.fully_verifiable_rate ?? "—")}
                </div>
                <div data-testid={`vgr-adapter-${row.profile_id}`}>
                  Adapter reliability: {adapterReliability(metrics)}
                </div>
                <div data-testid={`vgr-positive-${row.profile_id}`}>
                  Positive-authority readiness: {row.positive_authority_state ?? "—"}
                </div>
                <div data-testid={`vgr-negative-${row.profile_id}`}>
                  Negative-authority readiness: {row.negative_authority_state ?? "—"}
                </div>
                <div data-testid={`vgr-blocking-${row.profile_id}`}>
                  Blocking reasons: {(row.blocking_reasons ?? []).join(", ") || "—"}
                </div>
                <div data-testid={`vgr-disagreements-${row.profile_id}`}>
                  High-severity disagreements:{" "}
                  {disagreements.length
                    ? disagreements
                        .map((item) => {
                          const tags = Array.isArray(item.tags) ? item.tags.join("|") : "";
                          return `${String(item.attempt_id ?? "")}:${tags}`;
                        })
                        .join("; ")
                    : "—"}
                </div>
                <div data-testid={`vgr-overall-${row.profile_id}`}>
                  Overall readiness state: {row.overall_state ?? "—"}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
