"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type SemanticAnswerRepresentationComparisonDetail,
  fetchSemanticAnswerRepresentationComparisons,
  fetchSemanticAnswerRepresentationSchema,
} from "@/lib/api";

function pct(value: number | undefined | null): string {
  if (value === undefined || value === null || Number.isNaN(value)) return "—";
  return `${Math.round(value * 100)}%`;
}

function armMetrics(
  metrics: Record<string, unknown> | undefined,
  arm: string,
): Record<string, unknown> {
  const bucket = metrics?.[arm];
  return (bucket as Record<string, unknown> | undefined) ?? {};
}

export default function SemanticAnswerRepresentationPanel() {
  const [comparisons, setComparisons] = useState<SemanticAnswerRepresentationComparisonDetail[]>(
    [],
  );
  const [representationVersion, setRepresentationVersion] = useState<string | null>(null);
  const [packetVersion, setPacketVersion] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [cmp, schema] = await Promise.all([
        fetchSemanticAnswerRepresentationComparisons({ limit: 5 }),
        fetchSemanticAnswerRepresentationSchema(),
      ]);
      setComparisons(cmp.comparisons);
      setRepresentationVersion(schema.representation_version);
      setPacketVersion("1");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load semantic answer representation");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latest = comparisons[0] ?? null;
  const metrics = latest?.metrics ?? {};
  const direct = armMetrics(metrics, "direct_answer");
  const typed = armMetrics(metrics, "typed_representation");
  const paired = latest?.paired_results ?? {};
  const outcomes = (paired.outcomes as Record<string, number> | undefined) ?? {};
  const winRates = (paired.win_rates as Record<string, number> | undefined) ?? {};

  return (
    <article className="provider-card" data-testid="semantic-answer-representation-panel">
      <div className="provider-card-head">
        <h2>Typed Semantic Answer</h2>
        <button type="button" className="btn-secondary" onClick={() => void load()} disabled={loading}>
          Refresh
        </button>
      </div>

      <p className="provider-lab-lead" data-testid="sar-hidden-reasoning-notice">
        The representation records the answer being submitted. It does not expose hidden reasoning.
      </p>

      {error ? (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      ) : null}
      {loading && !latest ? (
        <p className="muted">Loading semantic answer representation evidence…</p>
      ) : null}

      <dl className="provider-meta">
        <div>
          <dt>Representation version</dt>
          <dd data-testid="sar-representation-version">
            {latest?.representation_version ?? representationVersion ?? "—"}
          </dd>
        </div>
        <div>
          <dt>Packet version</dt>
          <dd data-testid="sar-packet-version">{latest?.packet_version ?? packetVersion ?? "—"}</dd>
        </div>
        <div>
          <dt>Fixed provider</dt>
          <dd data-testid="sar-fixed-provider">{latest?.fixed_provider || "—"}</dd>
        </div>
        <div>
          <dt>Direct trusted success</dt>
          <dd data-testid="sar-direct-trusted">{pct(direct.trusted_success_ratio as number)}</dd>
        </div>
        <div>
          <dt>Typed trusted success</dt>
          <dd data-testid="sar-typed-trusted">{pct(typed.trusted_success_ratio as number)}</dd>
        </div>
        <div>
          <dt>Representation valid rate</dt>
          <dd data-testid="sar-representation-valid-rate">
            {pct(typed.representation_valid_rate as number)}
          </dd>
        </div>
        <div>
          <dt>Evidence ref valid rate</dt>
          <dd data-testid="sar-evidence-ref-valid">{pct(typed.evidence_ref_valid_rate as number)}</dd>
        </div>
        <div>
          <dt>Uncertainty accuracy</dt>
          <dd data-testid="sar-uncertainty-accuracy">
            {pct(typed.appropriate_uncertainty_rate as number)}
          </dd>
        </div>
        <div>
          <dt>Render success rate</dt>
          <dd data-testid="sar-render-success">{pct(typed.render_success_rate as number)}</dd>
        </div>
        <div>
          <dt>Factual trusted success</dt>
          <dd data-testid="sar-factual-success">{pct(typed.trusted_success_ratio as number)}</dd>
        </div>
        <div>
          <dt>Unsupported claims (typed)</dt>
          <dd data-testid="sar-unsupported-claims">{String(typed.unsupported_claim_count ?? "—")}</dd>
        </div>
        <div>
          <dt>Truth failures (typed)</dt>
          <dd data-testid="sar-truth-failures">{String(typed.critical_truth_failures ?? "—")}</dd>
        </div>
        <div>
          <dt>Terminal decision</dt>
          <dd data-testid="sar-terminal-decision">{latest?.decision ?? "—"}</dd>
        </div>
        <div>
          <dt>Authorization scope</dt>
          <dd data-testid="sar-authorization-scope">
            {latest?.authorization?.scope ?? "none"}
          </dd>
        </div>
      </dl>

      <div className="summary-subsection" data-testid="sar-paired-results">
        <h3>Paired outcomes</h3>
        <ul>
          <li>Direct wins: {outcomes.direct_answer_win ?? "—"}</li>
          <li>Typed wins: {outcomes.semantic_representation_win ?? "—"}</li>
          <li>Ties: {outcomes.tie ?? "—"}</li>
          <li>Typed win rate: {pct(winRates.semantic_representation)}</li>
        </ul>
      </div>

      <div className="summary-subsection" data-testid="sar-artifact-distinctions">
        <h3>Layer distinctions</h3>
        <ul>
          <li data-testid="sar-distinction-evidence">
            Evidence refs cite packet items; they do not invent answer content.
          </li>
          <li data-testid="sar-distinction-uncertainty">
            Uncertainty status records stated limits; it is not hidden reasoning.
          </li>
          <li data-testid="sar-distinction-payload">
            Answer payload is the submitted task answer (plain text or JSON).
          </li>
          <li data-testid="sar-distinction-rendering">
            Rendering projects payload exactly without repair or citation append.
          </li>
          <li data-testid="sar-distinction-evaluation">
            Independent evaluators judge rendered answers; representation validity is structural.
          </li>
        </ul>
      </div>
    </article>
  );
}
