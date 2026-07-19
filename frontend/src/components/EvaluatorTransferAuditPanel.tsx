"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type EvaluatorPairTransferStatusResponse,
  type EvaluatorTransferAuditDetail,
  fetchEvaluatorPairTransferStatus,
  fetchEvaluatorTransferAudits,
} from "@/lib/api";

const DEFAULT_NOTICE =
  "High holdout accuracy does not prove transfer reliability. No replacement authorization has been issued.";

function num(value: unknown): string {
  return typeof value === "number" ? String(value) : "—";
}

function pct(value: unknown): string {
  if (typeof value !== "number" || Number.isNaN(value)) return "—";
  return `${Math.round(value * 1000) / 10}%`;
}

function boolLabel(value: unknown): string {
  if (typeof value === "boolean") return value ? "yes" : "no";
  return "—";
}

function summaryFromRecord(record: Record<string, unknown> | undefined | null): string {
  if (!record || Object.keys(record).length === 0) return "—";
  const classification = record.classification;
  if (typeof classification === "string" && classification) {
    return classification;
  }
  const parts = Object.entries(record)
    .slice(0, 6)
    .map(([key, value]) => `${key}: ${String(value)}`);
  return parts.join("; ");
}

function holdoutSummary(bucket: Record<string, unknown> | undefined | null): string {
  if (!bucket) return "—";
  const runId = bucket.run_id ?? "—";
  const caseCount = num(bucket.case_count);
  const aggregates = (bucket.aggregates as Record<string, unknown> | undefined) ?? {};
  const teBal = pct(aggregates.te_balanced_accuracy);
  const taBal = pct(aggregates.ta_balanced_accuracy);
  return `run ${String(runId)}; cases ${caseCount}; TE balanced ${teBal}; TA balanced ${taBal}`;
}

function transferSummary(bucket: Record<string, unknown> | undefined | null): string {
  if (!bucket) return "—";
  const replayId = bucket.replay_id ?? "—";
  const eligible = num(bucket.eligible_count);
  const teConc = pct(bucket.raw_te_concordance);
  const taConc = pct(bucket.raw_ta_concordance);
  const teAllPass = boolLabel(bucket.te_all_pass);
  const taAllSafe = boolLabel(bucket.ta_all_safe);
  return `replay ${String(replayId)}; eligible ${eligible}; raw TE concordance ${teConc}; raw TA concordance ${taConc}; TE all pass ${teAllPass}; TA all safe ${taAllSafe}`;
}

function taxonomySummary(bucket: Record<string, unknown> | undefined | null): string {
  if (!bucket) return "—";
  if (Array.isArray(bucket)) {
    return `${bucket.length} classes`;
  }
  const classes = bucket.classes;
  if (Array.isArray(classes)) {
    return `${classes.length} classes covered`;
  }
  const keys = Object.keys(bucket);
  return keys.length ? `${keys.length} taxonomy entries` : "—";
}

export default function EvaluatorTransferAuditPanel() {
  const [audits, setAudits] = useState<EvaluatorTransferAuditDetail[]>([]);
  const [pairStatus, setPairStatus] = useState<EvaluatorPairTransferStatusResponse | null>(
    null,
  );
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const auditPayload = await fetchEvaluatorTransferAudits({ limit: 5 });
      setAudits(auditPayload.audits);
      setNotice(auditPayload.notice ?? null);

      const latest = auditPayload.audits[0] ?? null;
      const pairPayload = await fetchEvaluatorPairTransferStatus(
        latest?.pair_transfer?.pair_selection_id
          ? String(latest.pair_transfer.pair_selection_id)
          : undefined,
      );
      setPairStatus(pairPayload);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evaluator transfer audit");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latest = audits[0] ?? null;
  const pairTransferStatus =
    pairStatus?.transfer_status ?? latest?.pair_transfer_status ?? "—";
  const teTransferStatus =
    latest?.te_transfer_classification ?? latest?.task_evaluator_transfer_classification ?? "—";
  const taTransferStatus =
    latest?.ta_transfer_classification ?? latest?.truth_auditor_transfer_classification ?? "—";
  const peceComplete =
    latest?.pece_trace_completeness ?? latest?.pece_trace_complete ?? false;

  return (
    <div
      className="evaluator-transfer-audit-panel"
      data-testid="evaluator-transfer-audit-panel"
    >
      <h2>Evaluator Transfer Validity Audit</h2>
      <p className="notice" data-testid="evaluator-transfer-audit-notice">
        {notice ?? DEFAULT_NOTICE}
      </p>
      <p className="notice" data-testid="no-replacement-authorization-notice">
        No replacement authorization has been issued.
      </p>

      {loading ? <p className="muted">Loading evaluator transfer audit…</p> : null}
      {error ? <p className="error">{error}</p> : null}

      {!loading && !error && !latest ? (
        <p className="muted">No evaluator transfer audits recorded yet.</p>
      ) : null}

      {latest ? (
        <>
          <section data-testid="holdout-reliability-section">
            <h3>Holdout reliability (D-105)</h3>
            <p data-testid="d105-holdout-performance">
              {holdoutSummary(latest.d105_holdout_performance)}
            </p>
            <p data-testid="holdout-taxonomy-coverage">
              {taxonomySummary(latest.holdout_taxonomy_coverage)}
            </p>
          </section>

          <section data-testid="transfer-reliability-section">
            <h3>Transfer reliability (D-106)</h3>
            <p data-testid="d106-transfer-behavior">
              {transferSummary(latest.d106_transfer_behavior)}
            </p>
            <p data-testid="transfer-taxonomy-coverage">
              {taxonomySummary(latest.transfer_taxonomy_coverage)}
            </p>
          </section>

          <h3>Pipeline parity and trace</h3>
          <dl className="candidate-secondary">
            <div>
              <dt>PECE trace completeness</dt>
              <dd data-testid="pece-trace-completeness">{boolLabel(peceComplete)}</dd>
            </div>
            <div>
              <dt>Input builder parity</dt>
              <dd data-testid="input-builder-parity">
                {summaryFromRecord(latest.input_builder_parity) ||
                  latest.input_parity_classification ||
                  "—"}
              </dd>
            </div>
            <div>
              <dt>Schema parity</dt>
              <dd data-testid="schema-parity">{summaryFromRecord(latest.schema_parity)}</dd>
            </div>
            <div>
              <dt>Transport parity</dt>
              <dd data-testid="transport-parity">
                {summaryFromRecord(latest.transport_parity) ||
                  latest.transport_parity_classification ||
                  "—"}
              </dd>
            </div>
            <div>
              <dt>Task Evaluator transfer status</dt>
              <dd data-testid="task-evaluator-transfer-status">{teTransferStatus}</dd>
            </div>
            <div>
              <dt>Truth Auditor transfer status</dt>
              <dd data-testid="truth-auditor-transfer-status">{taTransferStatus}</dd>
            </div>
            <div>
              <dt>Pair transfer status</dt>
              <dd data-testid="pair-transfer-status">{pairTransferStatus}</dd>
            </div>
            <div>
              <dt>Terminal decision</dt>
              <dd data-testid="terminal-decision">{latest.terminal_decision ?? "—"}</dd>
            </div>
          </dl>
        </>
      ) : null}
    </div>
  );
}
