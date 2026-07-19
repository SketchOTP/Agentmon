"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type ExactResponseAuthorityTrialAttemptDetail,
  type ExactResponseAuthorityTrialDetail,
  type ExactResponseAuthorityTrialInvariantDetail,
  type ExactResponseProductionAuthorityCandidateDetail,
  fetchExactResponseAuthorityTrialAttempts,
  fetchExactResponseAuthorityTrialDisagreements,
  fetchExactResponseAuthorityTrialInvariants,
  fetchExactResponseAuthorityTrials,
  fetchExactResponseProductionAuthorityCandidates,
} from "@/lib/api";

const ISOLATED_NOTICE =
  "Trial authority applies only inside this isolated trial. It does not replace ordinary task outcomes or the legacy Task Evaluator.";

const PRODUCT_NOTICE =
  "XP, skills, badges, Golden Eval, evolution, and avatar state are not affected.";

function formatInvariantPhase(rows: ExactResponseAuthorityTrialInvariantDetail[]): string {
  if (!rows.length) return "—";
  return rows
    .map((row) => {
      const keys = Object.keys(row.invariants ?? {});
      return `${row.phase ?? "?"}: ${keys.length ? keys.join(", ") : "empty"}`;
    })
    .join("; ");
}

export default function ExactResponseAuthorityTrialPanel() {
  const [trial, setTrial] = useState<ExactResponseAuthorityTrialDetail | null>(null);
  const [attempts, setAttempts] = useState<ExactResponseAuthorityTrialAttemptDetail[]>([]);
  const [disagreementCount, setDisagreementCount] = useState(0);
  const [invariants, setInvariants] = useState<ExactResponseAuthorityTrialInvariantDetail[]>([]);
  const [candidate, setCandidate] = useState<ExactResponseProductionAuthorityCandidateDetail | null>(
    null,
  );
  const [notice, setNotice] = useState<string | null>(null);
  const [productNotice, setProductNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [trialsPayload, candidatesPayload] = await Promise.all([
        fetchExactResponseAuthorityTrials({ limit: 5 }),
        fetchExactResponseProductionAuthorityCandidates({ limit: 3 }),
      ]);
      const latest = trialsPayload.trials?.[0] ?? null;
      setTrial(latest);
      setCandidate(candidatesPayload.candidates?.[0] ?? null);
      setNotice(trialsPayload.notice ?? candidatesPayload.notice ?? ISOLATED_NOTICE);
      setProductNotice(
        trialsPayload.product_notice ?? candidatesPayload.product_notice ?? PRODUCT_NOTICE,
      );

      if (latest?.trial_id) {
        const [attemptsPayload, disagreementsPayload, invariantsPayload] = await Promise.all([
          fetchExactResponseAuthorityTrialAttempts(latest.trial_id),
          fetchExactResponseAuthorityTrialDisagreements(latest.trial_id),
          fetchExactResponseAuthorityTrialInvariants(latest.trial_id),
        ]);
        setAttempts(attemptsPayload.attempts ?? []);
        setDisagreementCount(disagreementsPayload.disagreements?.length ?? 0);
        setInvariants(invariantsPayload.invariants ?? []);
      } else {
        setAttempts([]);
        setDisagreementCount(0);
        setInvariants([]);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load exact response authority trial",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const metrics = trial?.metrics ?? {};
  const legacyAgree = Number(metrics.authority_legacy_agreement_count ?? 0);
  const legacyDisagree = Number(metrics.authority_legacy_disagreement_count ?? 0);
  const legacyTotal = legacyAgree + legacyDisagree;
  const legacyConcordance =
    legacyTotal > 0 ? `${legacyAgree}/${legacyTotal} agree` : disagreementCount ? "see disagreements" : "—";

  return (
    <div
      className="exact-response-authority-trial-panel"
      data-testid="exact-response-authority-trial-panel"
    >
      <h2>Exact Response Authority Trial</h2>
      <p data-testid="erat-isolated-notice">{notice ?? ISOLATED_NOTICE}</p>
      <p data-testid="erat-product-notice">{productNotice ?? PRODUCT_NOTICE}</p>

      {loading ? <p className="muted">Loading authority trial…</p> : null}
      {error ? (
        <p className="error" data-testid="erat-error">
          {error}
        </p>
      ) : null}

      {!trial ? (
        <p className="muted" data-testid="erat-empty">
          No authority trial recorded yet.
        </p>
      ) : (
        <>
          <div data-testid="erat-status">Status: {trial.status ?? "—"}</div>
          <div data-testid="erat-profile">
            Profile: {trial.profile ?? "—"} (v{trial.profile_version ?? "—"})
          </div>
          <div data-testid="erat-readiness-id">Readiness: {trial.readiness_id ?? "—"}</div>
          <div data-testid="erat-auth-scope">
            Authority scope: {trial.authority_scope ?? "—"} | production authority:{" "}
            {trial.production_authority ? "enabled" : "not enabled"}
          </div>
          <div data-testid="erat-positive-controls">
            Positive controls: {String(metrics.positive_controls_correct ?? "—")} /{" "}
            {String(metrics.positive_control_count ?? "—")} correct
          </div>
          <div data-testid="erat-negative-controls">
            Negative controls: {String(metrics.negative_controls_correct ?? "—")} /{" "}
            {String(metrics.negative_control_count ?? "—")} correct
          </div>
          <div data-testid="erat-auth-pass">
            Trial authoritative pass: {String(metrics.trial_authoritative_pass_count ?? 0)}
          </div>
          <div data-testid="erat-auth-fail">
            Trial authoritative fail: {String(metrics.trial_authoritative_fail_count ?? 0)}
          </div>
          <div data-testid="erat-provenance">
            Forward provenance integrity:{" "}
            {String(metrics.forward_provenance_integrity_rate ?? "—")} (
            {String(metrics.forward_provenance_verified_count ?? 0)} verified)
          </div>
          <div data-testid="erat-legacy-concordance">
            Legacy concordance: {legacyConcordance} | disagreements recorded: {disagreementCount}
          </div>
          <div data-testid="erat-truth-conflicts">
            Truth conflicts (pass blocked): {String(metrics.authority_pass_truth_blocked ?? 0)}
          </div>
          <div data-testid="erat-rollback">
            Rollback triggers: {String(metrics.rollback_trigger_count ?? 0)} | false pass/fail:{" "}
            {String(metrics.false_authoritative_pass_count ?? 0)} /{" "}
            {String(metrics.false_authoritative_fail_count ?? 0)}
          </div>
          <div data-testid="erat-invariants">
            Product invariants: {formatInvariantPhase(invariants)} | violation count:{" "}
            {String(metrics.product_state_invariant_violation_count ?? 0)}
          </div>
          <div data-testid="erat-terminal">
            Terminal decision: {trial.terminal_decision ?? "—"}
          </div>
          <div data-testid="erat-production-authority">
            Production authority: {candidate?.authority_status ?? trial.authority_status ?? "—"} |
            candidate: {candidate?.candidate_status ?? "—"} | attempts loaded: {attempts.length}
          </div>
        </>
      )}
    </div>
  );
}
