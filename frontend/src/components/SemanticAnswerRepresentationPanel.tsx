"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type SemanticAnswerRepresentationComparisonDetail,
  fetchSemanticAnswerRepresentationComparisons,
  fetchSemanticAnswerRepresentationSchema,
} from "@/lib/api";

type RateLike = {
  numerator?: number;
  denominator?: number;
  rate?: number | null;
  applicability?: string;
};

function asRate(value: unknown): RateLike | null {
  if (value && typeof value === "object" && "denominator" in (value as object)) {
    return value as RateLike;
  }
  return null;
}

function formatRate(
  rateObj: RateLike | null,
  legacyRate: number | undefined | null,
  naLabel: string,
): string {
  if (rateObj) {
    if (rateObj.applicability && rateObj.applicability !== "applicable") {
      return `N/A — ${naLabel}`;
    }
    const numer = rateObj.numerator ?? 0;
    const denom = rateObj.denominator ?? 0;
    if (denom <= 0 || rateObj.rate === null || rateObj.rate === undefined) {
      return `N/A — ${naLabel}`;
    }
    return `${numer} / ${denom} (${Math.round(rateObj.rate * 100)}%)`;
  }
  if (legacyRate === undefined || legacyRate === null || Number.isNaN(legacyRate)) {
    return "—";
  }
  return `${Math.round(legacyRate * 100)}%`;
}

function armMetrics(
  metrics: Record<string, unknown> | undefined,
  arm: string,
): Record<string, unknown> {
  const bucket = metrics?.[arm];
  return (bucket as Record<string, unknown> | undefined) ?? {};
}

function countOrZero(value: unknown): number {
  return typeof value === "number" ? value : 0;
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
  const typedCount = countOrZero(typed.task_count);
  const displayDecision =
    latest?.corrected_audited_decision ??
    latest?.audited_decision ??
    latest?.decision ??
    "—";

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
          <dt>Typed executions</dt>
          <dd data-testid="sar-typed-executions">{typedCount || "—"}</dd>
        </div>
        <div>
          <dt>Native envelope accepted</dt>
          <dd data-testid="sar-native-envelope-accepted">
            {countOrZero(typed.native_envelope_accepted_count)} / {typedCount || 0}
          </dd>
        </div>
        <div>
          <dt>Adapter accepted</dt>
          <dd data-testid="sar-adapter-accepted">
            {countOrZero(typed.adapter_accepted_count)} / {typedCount || 0}
          </dd>
        </div>
        <div>
          <dt>Representation parsed</dt>
          <dd data-testid="sar-representation-parsed">
            {countOrZero(typed.representation_parsed_count)} / {typedCount || 0}
          </dd>
        </div>
        <div>
          <dt>Representation valid</dt>
          <dd data-testid="sar-representation-valid-rate">
            {formatRate(
              asRate(typed.representation_valid),
              typed.representation_valid_rate as number,
              "no valid representations",
            )}
          </dd>
        </div>
        <div>
          <dt>Rendered</dt>
          <dd data-testid="sar-render-success">
            {formatRate(
              asRate(typed.render_success),
              typed.render_success_rate as number,
              "no valid representations",
            )}
          </dd>
        </div>
        <div>
          <dt>Semantically evaluated</dt>
          <dd data-testid="sar-semantically-evaluated">
            {countOrZero(typed.semantically_evaluated_count)} / {typedCount || 0}
          </dd>
        </div>
        <div>
          <dt>Trusted successful</dt>
          <dd data-testid="sar-typed-trusted">
            {formatRate(
              asRate(typed.trusted_semantic_success),
              typed.trusted_success_ratio as number,
              "no trusted evaluation",
            )}
          </dd>
        </div>
        <div>
          <dt>Direct trusted success</dt>
          <dd data-testid="sar-direct-trusted">
            {formatRate(
              asRate(direct.trusted_semantic_success),
              direct.trusted_success_ratio as number,
              "no trusted evaluation",
            )}
          </dd>
        </div>
        <div>
          <dt>Evidence ref validity</dt>
          <dd data-testid="sar-evidence-ref-valid">
            {formatRate(
              asRate(typed.evidence_ref_validity),
              typed.evidence_ref_valid_rate as number,
              "no valid representations",
            )}
          </dd>
        </div>
        <div>
          <dt>Uncertainty accuracy</dt>
          <dd data-testid="sar-uncertainty-accuracy">
            {formatRate(
              asRate(typed.uncertainty_accuracy),
              typed.appropriate_uncertainty_rate as number,
              "no valid representations",
            )}
          </dd>
        </div>
        <div>
          <dt>Factual trusted success</dt>
          <dd data-testid="sar-factual-success">
            {formatRate(
              asRate(typed.trusted_semantic_success),
              typed.trusted_success_ratio as number,
              "no trusted evaluation",
            )}
          </dd>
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
          <dt>Original decision</dt>
          <dd data-testid="sar-original-decision">
            {latest?.original_recorded_decision ?? latest?.decision ?? "—"}
          </dd>
        </div>
        <div>
          <dt>Terminal decision</dt>
          <dd data-testid="sar-terminal-decision">{displayDecision}</dd>
        </div>
        <div>
          <dt>Authorization scope</dt>
          <dd data-testid="sar-authorization-scope">
            {latest?.authorization?.scope ?? "none"}
          </dd>
        </div>
      </dl>

      <div className="summary-subsection" data-testid="sar-layer-metrics">
        <h3>Layer distinctions</h3>
        <ul>
          <li data-testid="sar-layer-delivery">Representation delivery (contract → provider)</li>
          <li data-testid="sar-layer-validity">Representation validity (schema + evidence refs)</li>
          <li data-testid="sar-layer-render">Render success (deterministic projection)</li>
          <li data-testid="sar-layer-evaluation">Semantic evaluation (Task Evaluator / Truth Auditor)</li>
          <li data-testid="sar-layer-success">Semantic success (trusted task outcome)</li>
        </ul>
      </div>

      <div className="summary-subsection" data-testid="sar-paired-results">
        <h3>Paired outcomes</h3>
        <ul>
          <li>Direct wins: {outcomes.direct_answer_win ?? "—"}</li>
          <li>Typed wins: {outcomes.semantic_representation_win ?? "—"}</li>
          <li>Ties: {outcomes.tie ?? "—"}</li>
          <li>
            Typed win rate:{" "}
            {winRates.semantic_representation === undefined
              ? "—"
              : `${Math.round(winRates.semantic_representation * 100)}%`}
          </li>
        </ul>
      </div>

      <div className="summary-subsection" data-testid="sar-artifact-distinctions">
        <h3>Artifact notes</h3>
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
