"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type ExactResponseAuthorityCanaryAttemptDetail,
  type ExactResponseAuthorityCanaryDetail,
  type ExactResponseAuthorityCanaryInvariantDetail,
  type ExactResponseProductionDeploymentCandidateDetail,
  disableExactResponseAuthorityCanary,
  fetchExactResponseAuthorityCanaryAttempts,
  fetchExactResponseAuthorityCanaryConsumerAudit,
  fetchExactResponseAuthorityCanaryDisagreements,
  fetchExactResponseAuthorityCanaryInvariants,
  fetchExactResponseAuthorityCanaries,
  fetchExactResponseProductionDeploymentCandidates,
} from "@/lib/api";

const CANARY_NOTICE =
  "This canary uses exact-response verification as completion authority only for eligible canary tasks.";

const PRODUCT_NOTICE =
  "Legacy evaluation continues in dual-run mode. XP, learning, skills, badges, Golden Eval, evolution, and avatar state remain disabled for canary tasks.";

const RESPONSE_NOTICE =
  "This completion decision is authoritative only within the bounded exact-response canary. It does not affect XP, skills, badges, Golden Eval, or evolution.";

function formatInvariantPhase(rows: ExactResponseAuthorityCanaryInvariantDetail[]): string {
  if (!rows.length) return "—";
  return rows
    .map((row) => {
      const keys = Object.keys(row.invariants ?? {});
      return `${row.phase ?? "?"}: ${keys.length ? keys.join(", ") : "empty"}`;
    })
    .join("; ");
}

function tasksCompleted(metrics: Record<string, unknown> | undefined): string {
  const done = Number(metrics?.total_attempts ?? 0);
  const max = Number(metrics?.maximum_tasks ?? 24);
  return `${done} / ${max || 24}`;
}

export default function ExactResponseAuthorityCanaryPanel() {
  const [canary, setCanary] = useState<ExactResponseAuthorityCanaryDetail | null>(null);
  const [attempts, setAttempts] = useState<ExactResponseAuthorityCanaryAttemptDetail[]>([]);
  const [disagreementCount, setDisagreementCount] = useState(0);
  const [invariants, setInvariants] = useState<ExactResponseAuthorityCanaryInvariantDetail[]>([]);
  const [quarantineCount, setQuarantineCount] = useState(0);
  const [candidate, setCandidate] = useState<ExactResponseProductionDeploymentCandidateDetail | null>(
    null,
  );
  const [notice, setNotice] = useState<string | null>(null);
  const [productNotice, setProductNotice] = useState<string | null>(null);
  const [responseNotice, setResponseNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [disabling, setDisabling] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [canariesPayload, candidatesPayload] = await Promise.all([
        fetchExactResponseAuthorityCanaries({ limit: 5 }),
        fetchExactResponseProductionDeploymentCandidates({ limit: 3 }),
      ]);
      const latest = canariesPayload.canaries?.[0] ?? null;
      setCanary(latest);
      setCandidate(candidatesPayload.candidates?.[0] ?? null);
      setNotice(canariesPayload.notice ?? candidatesPayload.notice ?? CANARY_NOTICE);
      setProductNotice(
        canariesPayload.product_notice ?? candidatesPayload.product_notice ?? PRODUCT_NOTICE,
      );
      setResponseNotice(
        canariesPayload.response_notice ?? candidatesPayload.response_notice ?? RESPONSE_NOTICE,
      );

      if (latest?.canary_id) {
        const [attemptsPayload, disagreementsPayload, invariantsPayload, auditPayload] =
          await Promise.all([
            fetchExactResponseAuthorityCanaryAttempts(latest.canary_id),
            fetchExactResponseAuthorityCanaryDisagreements(latest.canary_id),
            fetchExactResponseAuthorityCanaryInvariants(latest.canary_id),
            fetchExactResponseAuthorityCanaryConsumerAudit(latest.canary_id),
          ]);
        setAttempts(attemptsPayload.attempts ?? []);
        setDisagreementCount(disagreementsPayload.disagreements?.length ?? 0);
        setInvariants(invariantsPayload.invariants ?? []);
        setQuarantineCount(auditPayload.audits?.length ?? 0);
      } else {
        setAttempts([]);
        setDisagreementCount(0);
        setInvariants([]);
        setQuarantineCount(0);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load exact response authority canary");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const metrics = canary?.metrics ?? {};
  const legacyAgree = Number(metrics.authority_legacy_agreement_count ?? 0);
  const legacyDisagree = Number(metrics.authority_legacy_disagreement_count ?? 0);
  const legacyTotal = legacyAgree + legacyDisagree;
  const legacyConcordance =
    legacyTotal > 0 ? `${legacyAgree}/${legacyTotal} agree` : disagreementCount ? "see disagreements" : "—";

  const eligibleCount = attempts.filter((a) => a.completion_decision === "verified_pass").length;
  const ineligibleCount = attempts.filter(
    (a) => a.status === "skipped" || a.completion_decision === "verification_blocked",
  ).length;

  const handleDisable = async () => {
    if (!canary?.canary_id) return;
    setDisabling(true);
    try {
      await disableExactResponseAuthorityCanary(canary.canary_id, {
        actor: "operator",
        reason: "ui_disable",
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to disable canary");
    } finally {
      setDisabling(false);
    }
  };

  const isActive = canary?.status === "active" || canary?.status === "paused";

  return (
    <div className="exact-response-authority-canary-panel" data-testid="erac-panel">
      <h2>Exact Response Authority Canary</h2>
      <p data-testid="erac-notice">{notice ?? CANARY_NOTICE}</p>
      <p data-testid="erac-product-notice">{productNotice ?? PRODUCT_NOTICE}</p>
      <p className="muted" data-testid="erac-response-notice">
        {responseNotice ?? RESPONSE_NOTICE}
      </p>

      {loading ? <p className="muted">Loading authority canary…</p> : null}
      {error ? (
        <p className="error" data-testid="erac-error">
          {error}
        </p>
      ) : null}

      {!canary ? (
        <p className="muted" data-testid="erac-empty">
          No authority canary recorded yet.
        </p>
      ) : (
        <>
          <div data-testid="erac-status">Status: {canary.status ?? "—"}</div>
          <div data-testid="erac-profile">
            Profile: {canary.profile ?? "—"} (v{canary.profile_version ?? "—"})
          </div>
          <div data-testid="erac-readiness">Readiness: {canary.readiness_id ?? "—"}</div>
          <div data-testid="erac-trial-source">
            Trial source: {canary.trial_id ?? "—"} | candidate: {canary.production_candidate_id ?? "—"}
          </div>
          <div data-testid="erac-auth-scope">
            Authority scope: {canary.authority_scope ?? "—"} | production authority:{" "}
            {canary.production_authority ? "enabled" : "not enabled"}
          </div>
          <div data-testid="erac-task-limit">
            Task limit: {canary.maximum_tasks ?? 24} | duration hours:{" "}
            {canary.maximum_duration_hours ?? 72}
          </div>
          <div data-testid="erac-tasks-completed">Tasks completed: {tasksCompleted(metrics)}</div>
          <div data-testid="erac-time-remaining">Expires: {canary.expires_at ?? "—"}</div>
          <div data-testid="erac-kill-switch">Kill switch: {canary.kill_switch_status ?? "—"}</div>
          <div data-testid="erac-eligible">Eligible completions: {eligibleCount}</div>
          <div data-testid="erac-ineligible">Ineligible/skipped: {ineligibleCount}</div>
          <div data-testid="erac-auth-pass">
            Verified pass: {String(metrics.verified_pass_count ?? 0)}
          </div>
          <div data-testid="erac-auth-fail">
            Verified fail: {String(metrics.verified_fail_count ?? 0)}
          </div>
          <div data-testid="erac-provenance">
            Provenance integrity: {String(metrics.provenance_integrity_rate ?? "—")} (
            {String(metrics.provenance_verified_count ?? 0)} verified)
          </div>
          <div data-testid="erac-legacy-concordance">
            Legacy concordance: {legacyConcordance} | disagreements: {disagreementCount}
          </div>
          <div data-testid="erac-truth-blocked">
            Truth blocked: {String(metrics.truth_blocked_count ?? 0)}
          </div>
          <div data-testid="erac-quarantine">
            Downstream quarantine audits: {quarantineCount} (skipped_canary policy)
          </div>
          <div data-testid="erac-invariants">
            Product invariants: {formatInvariantPhase(invariants)} | violation count:{" "}
            {String(metrics.product_state_invariant_violation_count ?? 0)}
          </div>
          <div data-testid="erac-terminal">Terminal decision: {canary.terminal_decision ?? "—"}</div>
          <div data-testid="erac-production-authority">
            Production authority: {candidate?.authority_status ?? canary.authority_status ?? "—"} |
            candidate: {candidate?.candidate_status ?? "—"} | attempts loaded: {attempts.length}
          </div>
          {isActive ? (
            <button
              type="button"
              data-testid="erac-disable-button"
              disabled={disabling}
              onClick={() => void handleDisable()}
            >
              {disabling ? "Disabling…" : "Disable canary (one-way)"}
            </button>
          ) : null}
        </>
      )}
    </div>
  );
}
