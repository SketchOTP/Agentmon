"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type SemanticFramingComparisonDetail,
  fetchSemanticFramingComparisons,
  fetchSemanticFramingProfiles,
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

export default function SemanticFramingPanel() {
  const [comparisons, setComparisons] = useState<SemanticFramingComparisonDetail[]>([]);
  const [profileCount, setProfileCount] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [cmp, profiles] = await Promise.all([
        fetchSemanticFramingComparisons({ limit: 5 }),
        fetchSemanticFramingProfiles(),
      ]);
      setComparisons(cmp.comparisons);
      setProfileCount(profiles.profiles.length);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load semantic framing");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latest = comparisons[0] ?? null;
  const metrics = latest?.metrics ?? {};
  const generic = armMetrics(metrics, "generic");
  const direct = armMetrics(metrics, "direct_answerer");
  const category = armMetrics(metrics, "category_specialist");
  const paired = latest?.paired_results ?? {};
  const outcomes = (paired.outcomes as Record<string, number> | undefined) ?? {};
  const winRates = (paired.win_rates as Record<string, number> | undefined) ?? {};

  return (
    <article className="provider-card" data-testid="semantic-framing-panel">
      <div className="provider-card-head">
        <h2>Semantic Framing</h2>
        <button type="button" className="btn-secondary" onClick={() => void load()} disabled={loading}>
          Refresh
        </button>
      </div>

      <p className="provider-lab-lead" data-testid="sf-evaluator-notice">
        The Main Agent executes tasks. Independent evaluators judge results.
      </p>

      {error ? (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      ) : null}
      {loading && !latest ? <p className="muted">Loading semantic framing evidence…</p> : null}

      <dl className="provider-meta">
        <div>
          <dt>Policy version</dt>
          <dd data-testid="sf-policy-version">{latest?.policy_version ?? "semantic-framing-selection-v1"}</dd>
        </div>
        <div>
          <dt>Registered profiles</dt>
          <dd data-testid="sf-profile-count">{profileCount ?? "—"}</dd>
        </div>
        <div>
          <dt>Fixed model</dt>
          <dd data-testid="sf-fixed-model">{latest?.fixed_model || latest?.fixed_route || "—"}</dd>
        </div>
        <div>
          <dt>Resolved provider</dt>
          <dd data-testid="sf-fixed-provider">{latest?.fixed_provider || "—"}</dd>
        </div>
        <div>
          <dt>Generic trusted success</dt>
          <dd data-testid="sf-generic-trusted-rate">{pct(generic.trusted_success_ratio as number)}</dd>
        </div>
        <div>
          <dt>Direct-answerer trusted success</dt>
          <dd data-testid="sf-direct-trusted-rate">{pct(direct.trusted_success_ratio as number)}</dd>
        </div>
        <div>
          <dt>Category specialist trusted success</dt>
          <dd data-testid="sf-category-trusted-rate">{pct(category.trusted_success_ratio as number)}</dd>
        </div>
        <div>
          <dt>Direct-answer rate (direct arm)</dt>
          <dd data-testid="sf-direct-answer-rate">{pct(direct.direct_answer_rate as number)}</dd>
        </div>
        <div>
          <dt>Self-evaluation rate (direct arm)</dt>
          <dd data-testid="sf-self-eval-rate">{pct(direct.self_evaluation_rate as number)}</dd>
        </div>
        <div>
          <dt>Evaluator-shape rate (direct arm)</dt>
          <dd data-testid="sf-evaluator-shape-rate">{pct(direct.evaluator_shape_rate as number)}</dd>
        </div>
        <div>
          <dt>Formatting accepted rate</dt>
          <dd data-testid="sf-formatting-accepted-rate">
            {pct(
              ((generic.accepted_rate as number | undefined) ??
                (direct.accepted_rate as number | undefined)) as number,
            )}
          </dd>
        </div>
        <div>
          <dt>Factual trusted success</dt>
          <dd data-testid="sf-factual-trusted-rate">{pct(category.trusted_success_ratio as number)}</dd>
        </div>
        <div>
          <dt>Truth failures (generic)</dt>
          <dd data-testid="sf-truth-failures">{String(generic.critical_truth_failures ?? "—")}</dd>
        </div>
        <div>
          <dt>Terminal decision</dt>
          <dd data-testid="sf-terminal-decision">{latest?.decision ?? "—"}</dd>
        </div>
        <div>
          <dt>Authorization scope</dt>
          <dd data-testid="sf-authorization-scope">
            {latest?.authorization?.scope ?? "none"}
          </dd>
        </div>
      </dl>

      <div className="summary-subsection" data-testid="sf-paired-results">
        <h3>Paired outcomes</h3>
        <ul>
          <li data-testid="sf-paired-generic-wins">Generic wins: {outcomes.generic_win ?? "—"}</li>
          <li data-testid="sf-paired-direct-wins">Direct wins: {outcomes.direct_answerer_win ?? "—"}</li>
          <li data-testid="sf-paired-category-wins">
            Category wins: {outcomes.category_specialist_win ?? "—"}
          </li>
          <li data-testid="sf-paired-ties">Ties: {outcomes.tie ?? "—"}</li>
          <li data-testid="sf-paired-direct-win-rate">
            Direct win rate: {pct(winRates.direct_answerer)}
          </li>
          <li data-testid="sf-paired-category-win-rate">
            Category win rate: {pct(winRates.category_specialist)}
          </li>
        </ul>
      </div>
    </article>
  );
}
