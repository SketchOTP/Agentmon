"use client";

import { useCallback, useEffect, useState } from "react";

import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import { type MovesResponse, type MoveSkill, fetchMoves } from "@/lib/api";

import "./moves.css";

export default function MovesPage() {
  const [data, setData] = useState<MovesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadMoves = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await fetchMoves());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load moves");
      setData(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMoves();
  }, [loadMoves]);

  const capacity = data?.slot_capacity ?? 0;
  const skills = data?.skills ?? [];
  const emptySlots = Math.max(0, capacity - skills.length);
  const apiEmpty = !loading && !error && data !== null && skills.length === 0 && capacity === 0;

  return (
    <section className="moves-page">
      <header className="moves-header">
        <h1>Moves</h1>
        <p className="moves-lead">
          Active skill slots unlocked by level. Equipped moves load from the skills
          table; empty slots stay open until skills are promoted. Readiness and
          lifecycle proposals are telemetry-based guidance only—not mastery or rank.
        </p>
      </header>

      {loading && <LoadingState message="Loading move deck…" />}
      {!loading && error && <ErrorState message={error} onRetry={() => void loadMoves()} />}
      {apiEmpty && (
        <EmptyState
          title="No moves equipped"
          message="The API returned zero skills and zero slot capacity. Complete Origin Sequence or promote skills to populate this deck."
        />
      )}

      {!loading && !error && data && !apiEmpty && (
        <>
          <div className="moves-stats-panel">
            <div className="moves-stat">
              <span className="moves-stat-label">Agent Level</span>
              <span className="moves-stat-value">{data.agent_level}</span>
            </div>
            <div className="moves-stat">
              <span className="moves-stat-label">Active Slots</span>
              <span className="moves-stat-value">
                {skills.length} / {capacity}
              </span>
            </div>
            <div className="moves-stat">
              <span className="moves-stat-label">Open Slots</span>
              <span className="moves-stat-value">{emptySlots}</span>
            </div>
          </div>

          <div className="moves-slot-grid">
            {skills.map((skill) => (
              <MoveCard key={skill.id} skill={skill} active />
            ))}
            {Array.from({ length: emptySlots }, (_, index) => (
              <div key={`empty-${index}`} className="move-card move-card-empty">
                <span className="move-slot-badge move-slot-inactive">empty</span>
                <p className="move-empty-label">Open slot</p>
                <p className="move-empty-hint">Unlock or promote a skill to equip here.</p>
              </div>
            ))}
          </div>

          {skills.length === 0 && capacity > 0 && (
            <EmptyState
              title="All slots open"
              message="No skills are equipped yet. Open slots are shown above—promote or unlock moves to fill them."
            />
          )}
        </>
      )}
    </section>
  );
}

function formatSnakeLabel(label: string): string {
  return label
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function MoveCard({ skill, active }: { skill: MoveSkill; active: boolean }) {
  const readinessClass = `move-readiness-${skill.readiness_label.replace(/_/g, "-")}`;
  const proposalClass = `move-proposal-${skill.lifecycle_proposal.replace(/_/g, "-")}`;

  return (
    <article className={`move-card ${active ? "move-card-active" : ""}`}>
      <div className="move-card-head">
        <span className={`move-slot-badge ${active ? "move-slot-active" : "move-slot-inactive"}`}>
          {active ? "active" : "inactive"}
        </span>
        <span className="move-status-badge">{skill.status}</span>
        <span
          className={`move-readiness-badge ${readinessClass}`}
          title="Lifecycle readiness from battle telemetry — not mastery"
        >
          Readiness: {formatSnakeLabel(skill.readiness_label)}
        </span>
      </div>
      <h2 className="move-name">{skill.name}</h2>
      <p className="move-purpose">{skill.purpose}</p>
      <p className="move-readiness-reason">{skill.readiness_reason}</p>
      <div className="move-proposal-block">
        <span
          className={`move-proposal-badge ${proposalClass}`}
          title="Governed lifecycle proposal — requires Librarian review before any change"
        >
          Lifecycle proposal: {formatSnakeLabel(skill.lifecycle_proposal)}
        </span>
        <p className="move-proposal-reason">{skill.lifecycle_proposal_reason}</p>
      </div>
      <div className="move-usage">
        <span className="move-usage-stat">
          Uses <strong>{skill.usage.usage_count}</strong>
        </span>
        <span className="move-usage-stat">
          Helped <strong>{skill.usage.helped_count}</strong>
        </span>
        <span className="move-usage-stat">
          Hurt <strong>{skill.usage.hurt_count}</strong>
        </span>
        <span className="move-usage-stat">
          Irrelevant <strong>{skill.usage.irrelevant_count}</strong>
        </span>
        {skill.usage.last_used_at ? (
          <span className="move-usage-last">
            Last used {new Date(skill.usage.last_used_at).toLocaleString()}
            {skill.usage.last_task_id ? (
              <>
                {" "}
                ·{" "}
                <a className="move-task-link" href={`/battle-console?task=${skill.usage.last_task_id}`}>
                  task {skill.usage.last_task_id.slice(0, 8)}
                </a>
              </>
            ) : null}
          </span>
        ) : (
          <span className="move-usage-last move-usage-empty">No battle usage yet</span>
        )}
      </div>
      <div className="move-meta">
        <span className="move-domain-badge">{skill.domain}</span>
        <span className="move-trust-badge">{skill.trust_level}</span>
      </div>
    </article>
  );
}
