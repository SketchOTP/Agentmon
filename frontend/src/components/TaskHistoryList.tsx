"use client";

import { useState } from "react";

import ResultCard, { verdictBadgeClass } from "@/components/ResultCard";
import type { TaskHistoryItem } from "@/lib/api";

type TaskHistoryListProps = {
  tasks: TaskHistoryItem[];
  loading?: boolean;
  emptyMessage?: string;
  expandedId?: string | null;
  onExpandedChange?: (id: string | null) => void;
};

function truncate(text: string, max = 80): string {
  if (text.length <= max) return text;
  return `${text.slice(0, max).trimEnd()}…`;
}

function formatTime(iso: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

function formatXp(delta: number | null): string {
  if (delta == null) return "—";
  return delta > 0 ? `+${delta}` : `${delta}`;
}

export default function TaskHistoryList({
  tasks,
  loading = false,
  emptyMessage = "No tasks yet. Submit a prompt above to start your first battle.",
  expandedId: controlledExpandedId,
  onExpandedChange,
}: TaskHistoryListProps) {
  const [internalExpandedId, setInternalExpandedId] = useState<string | null>(null);
  const expandedId = controlledExpandedId ?? internalExpandedId;

  function setExpandedId(id: string | null) {
    if (onExpandedChange) {
      onExpandedChange(id);
    } else {
      setInternalExpandedId(id);
    }
  }

  function toggleRow(id: string) {
    setExpandedId(expandedId === id ? null : id);
  }

  return (
    <section className="task-history">
      <h2>Task history</h2>
      {loading && tasks.length === 0 && <p className="muted">Loading task history…</p>}
      {!loading && tasks.length === 0 && <p className="muted">{emptyMessage}</p>}
      {tasks.length > 0 && (
        <ul className="task-history-list">
          {tasks.map((task) => {
            const expanded = expandedId === task.id;
            const verdict = task.evaluation?.verdict;
            return (
              <li key={task.id} className={expanded ? "task-row expanded" : "task-row"}>
                <button
                  type="button"
                  className="task-row-summary"
                  onClick={() => toggleRow(task.id)}
                  aria-expanded={expanded}
                >
                  <span className="task-prompt">{truncate(task.user_prompt)}</span>
                  <span className={verdictBadgeClass(verdict)}>
                    {verdict ? verdict.replace(/_/g, " ") : "unscored"}
                  </span>
                  <span className={`task-xp ${task.xp_delta != null && task.xp_delta < 0 ? "xp-loss" : ""}`}>
                    {formatXp(task.xp_delta)}
                  </span>
                  <span className="task-time">{formatTime(task.completed_at ?? task.started_at)}</span>
                </button>
                {expanded && (
                  <div className="task-row-detail">
                    <ResultCard task={task} />
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
