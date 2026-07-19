import type { LivingStateResponse } from "@/lib/api";

type LivingStatePanelProps = {
  state: LivingStateResponse | null;
  loading?: boolean;
  error?: string | null;
  compact?: boolean;
};

function formatTimestamp(value: string | null, inferred: boolean): string {
  if (!value) {
    return inferred ? "timestamp unavailable (ordered by source)" : "—";
  }
  try {
    return new Date(value).toLocaleString();
  } catch {
    return value;
  }
}

export default function LivingStatePanel({
  state,
  loading = false,
  error = null,
  compact = false,
}: LivingStatePanelProps) {
  if (loading) {
    return (
      <section
        className="living-state-panel"
        aria-label="AgentMon living state"
        aria-busy="true"
        data-testid="living-state-panel"
      >
        <p className="living-state-loading" role="status">
          Observing living state…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="living-state-panel living-state-panel--error"
        aria-label="AgentMon living state"
        data-testid="living-state-panel"
      >
        <p className="living-state-error" role="status">
          {error}
        </p>
      </section>
    );
  }

  if (!state) {
    return null;
  }

  const timelinePreview = state.timeline.slice(0, compact ? 4 : 8);
  const battlesPreview = state.recent_battles.slice(0, compact ? 2 : 4);
  const counts = state.move_growth.counts;

  return (
    <section
      className={`living-state-panel${compact ? " living-state-panel--compact" : ""}`}
      aria-label="AgentMon living state inspection"
      data-testid="living-state-panel"
    >
      <header className="living-state-head">
        <h3 className="living-state-title">AgentMon Living State</h3>
        <span className="living-state-stage">{state.current_form.evolution_stage}</span>
      </header>
      <p className="living-state-note">{state.inspection_note}</p>

      <div className="living-state-section" data-testid="living-state-current-form">
        <h4>Current Form</h4>
        <p>
          Stage <strong>{state.current_form.evolution_stage}</strong>
          {state.current_form.avatar_genome_id ? (
            <>
              {" "}
              · genome{" "}
              <code>{state.current_form.avatar_genome_id.slice(0, 8)}…</code>
            </>
          ) : null}
        </p>
        <p className="living-state-muted">
          Avatar image: {state.current_form.avatar_image_status ?? "unknown"}
          {state.current_form.avatar_prompt_ready ? " · prompt ready" : ""}
        </p>
      </div>

      <div className="living-state-section" data-testid="living-state-growth">
        <h4>Growth</h4>
        <p>
          Level {state.growth.level} · {state.growth.total_xp} total XP ·{" "}
          {state.growth.current_level_xp}/{state.growth.xp_to_next_level} toward next level
        </p>
      </div>

      <div className="living-state-section" data-testid="living-state-battles">
        <h4>Recent Battles</h4>
        {battlesPreview.length === 0 ? (
          <p className="living-state-muted">No battles recorded yet.</p>
        ) : (
          <ul className="living-state-list">
            {battlesPreview.map((battle) => (
              <li key={battle.task_id}>
                <span className="living-state-list-primary">{battle.user_prompt.slice(0, 72)}</span>
                <span className="living-state-muted">
                  {battle.verdict ?? battle.status}
                  {battle.xp_delta != null ? ` · ${battle.xp_delta >= 0 ? "+" : ""}${battle.xp_delta} XP` : ""}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="living-state-section" data-testid="living-state-move-growth">
        <h4>Move Growth</h4>
        <p className="living-state-counts">
          proposed {counts.proposed ?? 0} · probation {counts.probation ?? 0} · active{" "}
          {counts.active ?? 0} · mastered {counts.mastered ?? 0} · rejected {counts.rejected ?? 0}
        </p>
      </div>

      <div className="living-state-section" data-testid="living-state-learning">
        <h4>Learning Cycle</h4>
        {state.recent_learning_cycles.length === 0 ? (
          <p className="living-state-muted">No post-battle learning cycles recorded.</p>
        ) : (
          <ul className="living-state-list">
            {state.recent_learning_cycles.slice(0, compact ? 1 : 3).map((cycle) => (
              <li key={cycle.task_id}>
                <span className="living-state-list-primary">
                  {cycle.ran ? "Cycle ran" : "Cycle skipped"}
                </span>
                <span className="living-state-muted">
                  {(cycle.summary_lines[0] ?? cycle.reason) || cycle.task_id.slice(0, 8)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="living-state-section" data-testid="living-state-evolution-trail">
        <h4>Evolution Trail</h4>
        {state.evolution_trail.length === 0 ? (
          <p className="living-state-muted">No evolution events yet.</p>
        ) : (
          <ul className="living-state-list">
            {state.evolution_trail.map((event) => (
              <li key={event.evolution_event_id}>
                {event.from_stage} → {event.to_stage}
                {event.created_at ? (
                  <span className="living-state-muted"> · {formatTimestamp(event.created_at, false)}</span>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="living-state-section" data-testid="living-state-avatar">
        <h4>Avatar State</h4>
        {state.avatar_events.length === 0 ? (
          <p className="living-state-muted">No avatar genome/image events beyond origin.</p>
        ) : (
          <ul className="living-state-list">
            {state.avatar_events.slice(0, compact ? 2 : 4).map((event) => (
              <li key={`${event.genome_id}-${event.event_kind}-${event.created_at}`}>
                {event.event_kind.replace(/_/g, " ")}
                {event.status ? ` (${event.status})` : ""}
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="living-state-section" data-testid="living-state-risks">
        <h4>Risks / Blockers</h4>
        {state.risks_blockers.length === 0 ? (
          <p className="living-state-muted">No risk signals from existing data.</p>
        ) : (
          <ul className="living-state-list living-state-risks">
            {state.risks_blockers.slice(0, compact ? 2 : 6).map((signal) => (
              <li key={`${signal.kind}-${signal.resource_id ?? signal.label}`}>
                <strong>{signal.label}</strong>
                <span className="living-state-muted"> — {signal.detail}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="living-state-section" data-testid="living-state-timeline">
        <h4>Recent Timeline</h4>
        {timelinePreview.length === 0 ? (
          <p className="living-state-muted">No timeline events yet.</p>
        ) : (
          <ol className="living-state-timeline">
            {timelinePreview.map((event, index) => (
              <li key={`${event.kind}-${event.resource_id ?? index}-${event.timestamp ?? index}`}>
                <span className="living-state-timeline-label">{event.label}</span>
                <span className="living-state-muted"> — {event.detail.slice(0, 80)}</span>
                <time className="living-state-timeline-time">
                  {formatTimestamp(event.timestamp, event.timestamp_inferred)}
                </time>
              </li>
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}
