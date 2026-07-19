"use client";

import type { EvolutionSignalIntegrationAuditResponse } from "@/lib/api";

type EvolutionSignalIntegrationPanelProps = {
  data: EvolutionSignalIntegrationAuditResponse | null;
  loading?: boolean;
  error?: string | null;
  compact?: boolean;
};

function statusClass(status: string): string {
  return `evolution-signal-status evolution-signal-status--${status.replace(/_/g, "-")}`;
}

function formatSignal(signal: string): string {
  return signal.replace(/_/g, " ");
}

export default function EvolutionSignalIntegrationPanel({
  data,
  loading = false,
  error = null,
  compact = false,
}: EvolutionSignalIntegrationPanelProps) {
  if (loading) {
    return (
      <section
        className="evolution-signal-panel"
        aria-label="Evolution Signal Integration"
        aria-busy="true"
        data-testid="evolution-signal-integration-panel"
      >
        <p className="evolution-signal-loading" role="status">
          Auditing evolution signal integration…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="evolution-signal-panel evolution-signal-panel--error"
        aria-label="Evolution Signal Integration"
        data-testid="evolution-signal-integration-panel"
      >
        <p className="evolution-signal-error" role="status">
          {error}
        </p>
      </section>
    );
  }

  if (!data) {
    return null;
  }

  return (
    <section
      className={`evolution-signal-panel${compact ? " evolution-signal-panel--compact" : ""}`}
      aria-label="Evolution Signal Integration"
      data-testid="evolution-signal-integration-panel"
    >
      <header className="evolution-signal-head">
        <h3 className="evolution-signal-title">Evolution Signal Integration</h3>
        <span
          className={statusClass(data.overall_status)}
          data-testid="evolution-signal-overall-status"
        >
          {data.overall_status}
        </span>
      </header>

      <p className="evolution-signal-note" data-testid="evolution-signal-note">
        Read-only inspection: signal exists vs signal connected vs signal affects readiness.
        No apply, evolve, grant, or fix controls.
      </p>

      <dl className="evolution-signal-summary" data-testid="evolution-signal-stage-summary">
        <div>
          <dt>Current stage</dt>
          <dd data-testid="evolution-signal-current-stage">{data.current_stage}</dd>
        </div>
        <div>
          <dt>Target stage</dt>
          <dd data-testid="evolution-signal-target-stage">{data.target_stage ?? "—"}</dd>
        </div>
        <div>
          <dt>Readiness decision</dt>
          <dd data-testid="evolution-signal-readiness-decision">{data.readiness_decision}</dd>
        </div>
      </dl>

      {data.critical_gaps.length > 0 ? (
        <div className="evolution-signal-gaps" data-testid="evolution-signal-critical-gaps">
          <h4>Critical gaps</h4>
          <ul>
            {data.critical_gaps.map((gap) => (
              <li key={gap}>{gap}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {data.recommended_next_integration ? (
        <p className="evolution-signal-recommendation" data-testid="evolution-signal-recommendation">
          Recommended next integration: {formatSignal(data.recommended_next_integration)}
          {data.recommended_next_integration_reason
            ? ` — ${data.recommended_next_integration_reason}`
            : ""}
        </p>
      ) : null}

      <ul className="evolution-signal-list">
        {data.signals.map((item) => (
          <li
            key={item.signal}
            className="evolution-signal-item"
            data-testid={`evolution-signal-item-${item.signal}`}
          >
            <div className="evolution-signal-item-head">
              <strong data-testid={`evolution-signal-name-${item.signal}`}>
                {formatSignal(item.signal)}
              </strong>
              <span
                className={statusClass(item.classification)}
                data-testid={`evolution-signal-classification-${item.signal}`}
              >
                {item.classification}
              </span>
            </div>
            <p className="evolution-signal-roles" data-testid={`evolution-signal-roles-${item.signal}`}>
              intended: {item.intended_role} · observed: {item.observed_role}
            </p>
            <p
              className="evolution-signal-provenance"
              data-testid={`evolution-signal-provenance-${item.signal}`}
            >
              source: {item.source.service} ({item.source.available ? "available" : "unavailable"})
              {item.provenance_present ? " · provenance present" : " · provenance missing"}
              {item.fresh === true ? " · fresh" : item.fresh === false ? " · stale" : ""}
            </p>
            {item.reasons.length > 0 ? (
              <ul className="evolution-signal-reasons">
                {item.reasons.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  );
}
