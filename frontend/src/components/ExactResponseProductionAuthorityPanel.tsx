"use client";

import { useCallback, useEffect, useState } from "react";

import {
  rollbackExactResponseProductionDeployment,
  type ExactResponseProductionAuthorityAttemptDetail,
  type ExactResponseProductionAuthorityDetail,
  type ExactResponseProductionAuthorityInvariantDetail,
  type ExactResponsePermanentAuthorityCandidateDetail,
  disableExactResponseProductionAuthority,
  fetchExactResponseProductionAuthorityAttempts,
  fetchExactResponseProductionAuthorityConsumerAudit,
  fetchExactResponseProductionAuthorityDisagreements,
  fetchExactResponseProductionAuthorityInvariants,
  fetchExactResponseProductionDeployments,
  fetchExactResponsePermanentAuthorityCandidates,
} from "@/lib/api";

const DEPLOYMENT_NOTICE =
  "Exact-response verification is the official completion authority only for eligible deterministic tasks in this bounded deployment.";

const PRODUCT_NOTICE =
  "XP, learning, skills, unknowns, badges, Golden Eval, evolution, and avatar consequences remain disabled for these tasks.";

const RESPONSE_NOTICE =
  "This completion decision is authoritative only within the bounded exact-response deployment. It does not affect XP, skills, badges, Golden Eval, or evolution.";

const SAMPLE_NOTICE =
  "Stubbed activation probes prove deployment mechanics but do not count toward permanent-authority evidence.";

function formatInvariantPhase(rows: ExactResponseProductionAuthorityInvariantDetail[]): string {
  if (!rows.length) return "—";
  return rows
    .map((row) => {
      const keys = Object.keys(row.invariants ?? {});
      return `${row.phase ?? "?"}: ${keys.length ? keys.join(", ") : "empty"}`;
    })
    .join("; ");
}

function naturalSampleProgress(metrics: Record<string, unknown> | undefined): string {
  const done = Number(
    metrics?.natural_production_task_count ?? metrics?.total_attempts ?? 0,
  );
  const max = Number(metrics?.maximum_tasks ?? 100);
  return `${done} / ${max || 100}`;
}

export default function ExactResponseProductionAuthorityPanel() {
  const [deployment, setDeployment] = useState<ExactResponseProductionAuthorityDetail | null>(null);
  const [attempts, setAttempts] = useState<ExactResponseProductionAuthorityAttemptDetail[]>([]);
  const [disagreementCount, setDisagreementCount] = useState(0);
  const [invariants, setInvariants] = useState<ExactResponseProductionAuthorityInvariantDetail[]>([]);
  const [quarantineCount, setQuarantineCount] = useState(0);
  const [candidate, setCandidate] = useState<ExactResponsePermanentAuthorityCandidateDetail | null>(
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
        fetchExactResponseProductionDeployments({ limit: 5 }),
        fetchExactResponsePermanentAuthorityCandidates({ limit: 3 }),
      ]);
      const latest = canariesPayload.deployments?.[0] ?? null;
      setDeployment(latest);
      setCandidate(candidatesPayload.candidates?.[0] ?? null);
      setNotice(canariesPayload.notice ?? candidatesPayload.notice ?? DEPLOYMENT_NOTICE);
      setProductNotice(canariesPayload.product_notice ?? PRODUCT_NOTICE);
      setResponseNotice(canariesPayload.response_notice ?? RESPONSE_NOTICE);

      if (latest?.deployment_id) {
        const [attemptsPayload, disagreementsPayload, invariantsPayload, auditPayload] =
          await Promise.all([
            fetchExactResponseProductionAuthorityAttempts(latest.deployment_id),
            fetchExactResponseProductionAuthorityDisagreements(latest.deployment_id),
            fetchExactResponseProductionAuthorityInvariants(latest.deployment_id),
            fetchExactResponseProductionAuthorityConsumerAudit(latest.deployment_id),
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
      setError(err instanceof Error ? err.message : "Failed to load exact response authority deployment");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const metrics = deployment?.metrics ?? {};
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
    if (!deployment?.deployment_id) return;
    setDisabling(true);
    try {
      await disableExactResponseProductionAuthority(deployment.deployment_id, {
        actor: "operator",
        reason: "ui_disable",
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to disable deployment");
    } finally {
      setDisabling(false);
    }
  };

  const [rollingBack, setRollingBack] = useState(false);
  const handleRollback = async () => {
    if (!deployment?.deployment_id) return;
    setRollingBack(true);
    try {
      await rollbackExactResponseProductionDeployment(deployment.deployment_id, {
        actor: "operator",
        reason: "ui_rollback_future_tasks",
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to rollback deployment");
    } finally {
      setRollingBack(false);
    }
  };

  const isActive = deployment?.status === "active" || deployment?.status === "paused";
  const canRollback = deployment?.status === "killed" || deployment?.status === "expired" || deployment?.status === "completed" || deployment?.status === "paused";

  return (
    <div className="exact-response-production-deployments-panel" data-testid="erpd-panel">
      <h2>Exact Response Production Authority</h2>
      <p data-testid="erpd-notice">{notice ?? DEPLOYMENT_NOTICE}</p>
      <p data-testid="erpd-product-notice">{productNotice ?? PRODUCT_NOTICE}</p>
      <p className="muted" data-testid="erpd-response-notice">
        {responseNotice ?? RESPONSE_NOTICE}
      </p>
      <p className="muted" data-testid="erpd-sample-notice">
        {SAMPLE_NOTICE}
      </p>

      {loading ? <p className="muted">Loading authority deployment…</p> : null}
      {error ? (
        <p className="error" data-testid="erpd-error">
          {error}
        </p>
      ) : null}

      {!deployment ? (
        <p className="muted" data-testid="erpd-empty">
          No authority deployment recorded yet.
        </p>
      ) : (
        <>
          <div data-testid="erpd-status">Status: {deployment.status ?? "—"}</div>
          <div data-testid="erpd-profile">
            Profile: {deployment.profile ?? "—"} (v{deployment.profile_version ?? "—"})
          </div>
          <div data-testid="erpd-readiness">Readiness: {deployment.readiness_id ?? "—"}</div>
          <div data-testid="erpd-trial-source">
            Trial source: {deployment.trial_id ?? "—"} | candidate: {deployment.production_candidate_id ?? "—"}
          </div>
          <div data-testid="erpd-auth-scope">
            Authority scope: {deployment.authority_scope ?? "—"} | production authority:{" "}
            {deployment.production_authority ? "enabled" : "not enabled"}
          </div>
          <div data-testid="erpd-task-limit">
            Task limit: {deployment.maximum_tasks ?? 100} | duration days:{" "}
            {deployment.maximum_duration_days ?? 14}
          </div>
          <div data-testid="erpd-natural-sample">
            Natural production sample: {naturalSampleProgress(metrics)}
          </div>
          <div data-testid="erpd-tasks-remaining">
            Remaining task allowance: {String(metrics.tasks_remaining ?? "—")}
          </div>
          <div data-testid="erpd-stub-probes">
            Stub activation probes (excluded):{" "}
            {String(metrics.stub_activation_probe_count ?? 0)}
          </div>
          <div data-testid="erpd-ineligible-probes">
            Ineligible probes (excluded): {String(metrics.ineligible_task_count ?? ineligibleCount)}
          </div>
          <div data-testid="erpd-activation-probes">
            Activation probes (excluded): {String(metrics.activation_probe_count ?? 0)}
          </div>
          <div data-testid="erpd-test-fixture">
            Test/fixture attempts (excluded): {String(metrics.test_fixture_attempt_count ?? 0)}
          </div>
          <div data-testid="erpd-authorization">
            Authorization: {deployment.authorization_id ?? "—"}
          </div>
          <div data-testid="erpd-time-remaining">Expires: {deployment.expires_at ?? "—"}</div>
          <div data-testid="erpd-kill-switch">Kill switch: {deployment.kill_switch_status ?? "—"}</div>
          <div data-testid="erpd-eligible">
            Eligible completions: {eligibleCount} | threshold-counted:{" "}
            {String(metrics.natural_production_task_count ?? 0)}
          </div>
          <div data-testid="erpd-ineligible">Ineligible/skipped: {ineligibleCount}</div>
          <div data-testid="erpd-auth-pass">
            Verified pass: {String(metrics.verified_pass_count ?? 0)}
          </div>
          <div data-testid="erpd-auth-fail">
            Verified fail: {String(metrics.verified_fail_count ?? 0)}
          </div>
          <div data-testid="erpd-provenance">
            Provenance integrity: {String(metrics.provenance_integrity_rate ?? "—")} (
            {String(metrics.provenance_verified_count ?? 0)} verified)
          </div>
          <div data-testid="erpd-legacy-concordance">
            Legacy concordance: {legacyConcordance} | disagreements: {disagreementCount}
          </div>
          <div data-testid="erpd-truth-blocked">
            Truth blocked: {String(metrics.truth_blocked_count ?? 0)}
          </div>
          <div data-testid="erpd-quarantine">
            Downstream quarantine audits: {quarantineCount} (skipped_deployment policy)
          </div>
          <div data-testid="erpd-invariants">
            Product invariants: {formatInvariantPhase(invariants)} | violation count:{" "}
            {String(metrics.product_state_invariant_violation_count ?? 0)}
          </div>
          <div data-testid="erpd-terminal">
            Terminal decision: {deployment.terminal_decision || "—"}
          </div>
          <div data-testid="erpd-production-authority">
            Production authority: {candidate?.authority_status ?? deployment.authority_status ?? "—"} |
            candidate: {candidate?.candidate_status ?? "—"} | attempts loaded: {attempts.length}
          </div>
          {isActive || canRollback ? (
            <>
              {isActive ? (
                <button
                  type="button"
                  data-testid="erpd-disable-button"
                  disabled={disabling}
                  onClick={() => void handleDisable()}
                >
                  {disabling ? "Disabling…" : "Disable limited exact-response authority"}
                </button>
              ) : null}
              {canRollback ? (
                <button
                  type="button"
                  data-testid="erpd-rollback"
                  disabled={rollingBack}
                  onClick={() => void handleRollback()}
                >
                  {rollingBack ? "Rolling back…" : "Rollback future tasks to legacy authority"}
                </button>
              ) : null}
            </>
          ) : null}
        </>
      )}
    </div>
  );
}
