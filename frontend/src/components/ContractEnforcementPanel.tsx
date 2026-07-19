"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type ContractEnforcementComparisonDetail,
  type ProviderContractCapability,
  fetchContractEnforcementComparisons,
  fetchProviderContractCapabilities,
} from "@/lib/api";

function pct(value: number | undefined | null): string {
  if (value === undefined || value === null || Number.isNaN(value)) return "—";
  return `${Math.round(value * 100)}%`;
}

function capStatus(
  caps: ProviderContractCapability[],
  probe: string,
): string {
  const hit = caps.find((c) => c.probe_name === probe);
  return hit?.status ?? "—";
}

export default function ContractEnforcementPanel() {
  const [comparisons, setComparisons] = useState<ContractEnforcementComparisonDetail[]>([]);
  const [capabilities, setCapabilities] = useState<ProviderContractCapability[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [cmp, caps] = await Promise.all([
        fetchContractEnforcementComparisons({ limit: 5 }),
        fetchProviderContractCapabilities({ limit: 100 }),
      ]);
      setComparisons(cmp.comparisons);
      setCapabilities(caps.capabilities);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load contract enforcement");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latest = comparisons[0] ?? null;
  const metrics = latest?.metrics ?? {};
  const control = (metrics.control as Record<string, number> | undefined) ?? {};
  const treatment = (metrics.treatment as Record<string, number> | undefined) ?? {};
  const enforcement = (metrics.enforcement as Record<string, string> | undefined) ?? {};
  const model = latest?.models?.[0];
  const routeCaps = capabilities.filter((c) => !model || c.route === model.route);

  return (
    <article className="provider-card" data-testid="contract-enforcement-panel">
      <div className="provider-card-head">
        <h2>Contract Enforcement</h2>
        <button type="button" className="btn-secondary" onClick={() => void load()} disabled={loading}>
          Refresh
        </button>
      </div>

      <p className="provider-lab-lead" data-testid="ce-distinction-note">
        Prompt requests a format. Provider may enforce a schema. Envelope validation and factual
        correctness are separate.
      </p>
      <p className="muted" data-testid="ce-routing-note">
        RouterBot is primary. LM Studio is final fail-safe only. Global routing is unchanged.
      </p>

      {error ? (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      ) : null}
      {loading && !latest ? <p className="muted">Loading contract enforcement evidence…</p> : null}

      <dl className="provider-meta">
        <div>
          <dt>Provider / model</dt>
          <dd data-testid="ce-provider-model">
            {model ? `${model.route} (${model.role || "candidate"})` : "—"}
          </dd>
        </div>
        <div>
          <dt>Strict JSON schema</dt>
          <dd data-testid="ce-strict-schema-status">
            {capStatus(routeCaps.length ? routeCaps : capabilities, "json_schema_strict")}
          </dd>
        </div>
        <div>
          <dt>Tool calling</dt>
          <dd data-testid="ce-tool-call-status">
            {capStatus(routeCaps.length ? routeCaps : capabilities, "forced_tool_choice")}
          </dd>
        </div>
        <div>
          <dt>JSON object</dt>
          <dd data-testid="ce-json-object-status">
            {capStatus(routeCaps.length ? routeCaps : capabilities, "json_object")}
          </dd>
        </div>
        <div>
          <dt>Capability probe time</dt>
          <dd data-testid="ce-probe-time">
            {(routeCaps[0] ?? capabilities[0])?.created_at ?? "—"}
          </dd>
        </div>
        <div>
          <dt>Selected enforcement mode</dt>
          <dd data-testid="ce-enforcement-mode">
            {enforcement.mode || treatment.enforcement_mode || "—"}
          </dd>
        </div>
        <div>
          <dt>Control compliance</dt>
          <dd data-testid="ce-control-compliance">{pct(control.valid_envelope_rate)}</dd>
        </div>
        <div>
          <dt>Treatment compliance</dt>
          <dd data-testid="ce-treatment-compliance">{pct(treatment.valid_envelope_rate)}</dd>
        </div>
        <div>
          <dt>Valid envelope rate</dt>
          <dd data-testid="ce-valid-envelope-rate">{pct(treatment.valid_envelope_rate)}</dd>
        </div>
        <div>
          <dt>Valid projected payload</dt>
          <dd data-testid="ce-valid-projected-rate">
            {pct(treatment.valid_projected_payload_rate)}
          </dd>
        </div>
        <div>
          <dt>Evaluator-shape rate</dt>
          <dd data-testid="ce-evaluator-shape-rate">{pct(treatment.evaluator_shape_rate)}</dd>
        </div>
        <div>
          <dt>Trusted semantic success</dt>
          <dd data-testid="ce-trusted-success">{pct(treatment.trusted_success_ratio)}</dd>
        </div>
        <div>
          <dt>Truth failures</dt>
          <dd data-testid="ce-truth-failures">
            {treatment.critical_truth_failures ?? "—"}
          </dd>
        </div>
        <div>
          <dt>Terminal decision</dt>
          <dd data-testid="ce-terminal-decision">{latest?.decision ?? "—"}</dd>
        </div>
        <div>
          <dt>Authorization scope</dt>
          <dd data-testid="ce-authorization-scope">
            {latest?.authorization?.scope ?? "none"}
          </dd>
        </div>
        <div>
          <dt>RouterBot primary</dt>
          <dd data-testid="ce-routerbot-primary">yes</dd>
        </div>
        <div>
          <dt>LM Studio fail-closed</dt>
          <dd data-testid="ce-lm-studio-failsafe">fail-safe only</dd>
        </div>
      </dl>

      <div className="summary-subsection" data-testid="ce-artifact-legend">
        <h3>Artifact distinctions</h3>
        <ul>
          <li data-testid="ce-legend-prompt">Prompt requested a format</li>
          <li data-testid="ce-legend-native">Provider enforced a schema</li>
          <li data-testid="ce-legend-envelope">Envelope validated</li>
          <li data-testid="ce-legend-projected">Task payload projected</li>
          <li data-testid="ce-legend-factual">Task answer was factually correct</li>
        </ul>
      </div>
    </article>
  );
}
