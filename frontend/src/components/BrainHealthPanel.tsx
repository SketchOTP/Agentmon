import type { BrainHealthResponse } from "@/lib/api";

type BrainHealthPanelProps = {
  health: BrainHealthResponse | null;
  loading?: boolean;
  error?: string | null;
  compact?: boolean;
};

function statusClass(status: string): string {
  return `brain-health-status brain-health-status--${status.replace(/_/g, "-")}`;
}

function formatMetric(value: unknown): string {
  if (value === null || value === undefined) {
    return "—";
  }
  if (typeof value === "boolean") {
    return value ? "yes" : "no";
  }
  return String(value);
}

export default function BrainHealthPanel({
  health,
  loading = false,
  error = null,
  compact = false,
}: BrainHealthPanelProps) {
  if (loading) {
    return (
      <section
        className="brain-health-panel"
        aria-label="Brain Health"
        aria-busy="true"
        data-testid="brain-health-panel"
      >
        <p className="brain-health-loading" role="status">
          Inspecting Brain Health…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="brain-health-panel brain-health-panel--error"
        aria-label="Brain Health"
        data-testid="brain-health-panel"
      >
        <p className="brain-health-error" role="status">
          {error}
        </p>
      </section>
    );
  }

  if (!health) {
    return null;
  }

  const sqlite = health.sqlite_health;
  const kuzu = health.kuzu_health;
  const skills = health.skill_health;
  const unknowns = health.unknown_health;
  const embeddings = health.embedding_health;
  const dedupeLinks = health.dedupe_link_health;
  const archiveOutcomes = health.archive_outcome_health;

  return (
    <section
      className={`brain-health-panel${compact ? " brain-health-panel--compact" : ""}`}
      aria-label="Brain Health inspection"
      data-testid="brain-health-panel"
    >
      <header className="brain-health-head">
        <h3 className="brain-health-title">Brain Health</h3>
        <span className={statusClass(health.overall_status)} data-testid="brain-health-overall">
          {health.overall_status}
        </span>
      </header>
      <p className="brain-health-note">{health.inspection_note}</p>

      <div className="brain-health-section" data-testid="brain-health-risks">
        <h4>Key Risks</h4>
        {health.key_risks.length === 0 ? (
          <p className="brain-health-muted">No risks from available signals.</p>
        ) : (
          <ul className="brain-health-list brain-health-risks">
            {health.key_risks.map((risk) => (
              <li key={`${risk.kind}-${risk.label}`}>
                <strong>{risk.label}</strong>
                <span className="brain-health-muted"> — {risk.detail}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="brain-health-section" data-testid="brain-health-missing-signals">
        <h4>Missing Signals</h4>
        {health.missing_signals.length === 0 ? (
          <p className="brain-health-muted">All supported metrics computed.</p>
        ) : (
          <ul className="brain-health-list">
            {health.missing_signals.map((signal) => (
              <li key={signal}>
                <span className={statusClass("missing_signal")}>{signal}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="brain-health-section" data-testid="brain-health-sqlite">
        <h4>SQLite / Ledger</h4>
        <p className="brain-health-summary">
          XP events: {formatMetric(sqlite.xp_ledger_event_count.value)} · recent:{" "}
          {formatMetric(sqlite.recent_xp_event_count.value)} · append-only:{" "}
          {formatMetric(sqlite.append_only_trigger_present.value)}
        </p>
      </div>

      <div className="brain-health-section" data-testid="brain-health-kuzu">
        <h4>Kuzu / Sync</h4>
        <p className="brain-health-summary">
          Kuzu: {formatMetric(kuzu.kuzu_available.value)} · agent node:{" "}
          {formatMetric(kuzu.agent_node_present.value)}
          {kuzu.known_sync_warnings.length > 0 ? (
            <> · warnings: {kuzu.known_sync_warnings.join("; ")}</>
          ) : null}
        </p>
      </div>

      <div className="brain-health-section" data-testid="brain-health-skills">
        <h4>Skills / Moves</h4>
        <p className="brain-health-summary">
          total {formatMetric(skills.total_moves.value)} · active{" "}
          {formatMetric(skills.active_count.value)} · mastered{" "}
          {formatMetric(skills.mastered_count.value)} · rejected{" "}
          {formatMetric(skills.rejected_count.value)}
        </p>
      </div>

      <div className="brain-health-section" data-testid="brain-health-unknowns">
        <h4>Unknowns / Knowledge</h4>
        <p className="brain-health-summary">
          open {formatMetric(unknowns.open_unknown_count.value)} · resolved{" "}
          {formatMetric(unknowns.resolved_unknown_count.value)} · claims{" "}
          {unknowns.knowledge_claim_count.status === "missing_signal" ||
          unknowns.knowledge_claim_count.status === "limited"
            ? unknowns.knowledge_claim_count.status
            : formatMetric(unknowns.knowledge_claim_count.value)}
        </p>
      </div>

      <div className="brain-health-section" data-testid="brain-health-embeddings">
        <h4>Embeddings</h4>
        <p className="brain-health-summary">
          provider configured: {formatMetric(embeddings.embedding_provider_configured.value)} ·
          status: {formatMetric(embeddings.embedding_provider_status.value)} · embedded nodes:{" "}
          {formatMetric(embeddings.embedded_node_count.value)}
        </p>
      </div>

      {dedupeLinks ? (
        <div className="brain-health-section" data-testid="brain-health-dedupe-links">
          <h4>Dedupe Link Influence</h4>
          <p className="brain-health-summary" data-testid="brain-health-dedupe-influence-note">
            {dedupeLinks.readiness_influence_note}
          </p>
          <p className="brain-health-summary">
            links {formatMetric(dedupeLinks.duplicate_link_count.value)} · ready{" "}
            {formatMetric(dedupeLinks.ready_duplicate_link_count.value)} · blocked{" "}
            {formatMetric(dedupeLinks.blocked_duplicate_link_count.value)} · status{" "}
            {formatMetric(dedupeLinks.duplicate_link_health_status.value)}
          </p>
          {dedupeLinks.duplicate_evidence_risk_summary.length > 0 ? (
            <ul className="brain-health-list" data-testid="brain-health-dedupe-risk-summary">
              {dedupeLinks.duplicate_evidence_risk_summary.map((item) => (
                <li key={item.readiness_id}>
                  <strong>{item.link_type}</strong>
                  <span className="brain-health-muted"> — {item.summary}</span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {archiveOutcomes ? (
        <div className="brain-health-section" data-testid="brain-health-archive-outcomes">
          <h4>Archive Outcome Integrity</h4>
          <p className="brain-health-summary" data-testid="brain-health-archive-outcome-note">
            {archiveOutcomes.readiness_influence_note}
          </p>
          <p className="brain-health-summary">
            executions {formatMetric(archiveOutcomes.archive_execution_count.value)} · verified{" "}
            {formatMetric(archiveOutcomes.verified_archive_outcome_count.value)} · inconsistent{" "}
            {formatMetric(archiveOutcomes.inconsistent_archive_outcome_count.value)} · missing
            tombstone {formatMetric(archiveOutcomes.missing_archive_tombstone_count.value)} ·
            selector leak {formatMetric(archiveOutcomes.archived_skill_selector_leak_count.value)}
          </p>
        </div>
      ) : null}
    </section>
  );
}
