"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import ResultCard from "@/components/ResultCard";
import AgentGrowthPanel from "@/components/AgentGrowthPanel";
import TaskHistoryList from "@/components/TaskHistoryList";
import {
  type AgentProfile,
  type MoveSkill,
  type MovesResponse,
  type TaskHistoryItem,
  type TaskListResponse,
  type TaskSubmitResponse,
  fetchAgentSummary,
  fetchJson,
  fetchMoves,
} from "@/lib/api";
import { recommendationMap, recommendMoves } from "@/lib/recommend-moves";

import "./battle.css";

export default function BattleConsolePage() {
  const [prompt, setPrompt] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [latestResult, setLatestResult] = useState<TaskHistoryItem | null>(null);
  const [evaluationFailed, setEvaluationFailed] = useState(false);

  const [tasks, setTasks] = useState<TaskHistoryItem[]>([]);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const [growth, setGrowth] = useState<AgentProfile | null>(null);
  const [growthLoading, setGrowthLoading] = useState(true);
  const [growthError, setGrowthError] = useState<string | null>(null);

  const [moves, setMoves] = useState<MovesResponse | null>(null);
  const [movesLoading, setMovesLoading] = useState(true);
  const [movesError, setMovesError] = useState<string | null>(null);
  const [selectedMoveIds, setSelectedMoveIds] = useState<string[]>([]);

  const selectionCap = moves?.slot_capacity ?? 4;
  const moveRecommendations = useMemo(
    () => recommendMoves(prompt, moves?.skills ?? []),
    [prompt, moves?.skills],
  );
  const moveRecommendationReasons = useMemo(
    () => recommendationMap(moveRecommendations),
    [moveRecommendations],
  );
  const orderedSkills = useMemo(() => {
    const skills = moves?.skills ?? [];
    if (moveRecommendations.length === 0) {
      return skills;
    }
    const rank = new Map(
      moveRecommendations.map((item, index) => [item.skillId, index]),
    );
    return [...skills].sort((left, right) => {
      const leftRank = rank.get(left.id);
      const rightRank = rank.get(right.id);
      if (leftRank !== undefined && rightRank !== undefined) {
        return leftRank - rightRank;
      }
      if (leftRank !== undefined) {
        return -1;
      }
      if (rightRank !== undefined) {
        return 1;
      }
      return left.name.localeCompare(right.name);
    });
  }, [moves?.skills, moveRecommendations]);

  const loadMoves = useCallback(async () => {
    setMovesLoading(true);
    setMovesError(null);
    try {
      setMoves(await fetchMoves());
    } catch (err) {
      setMovesError(err instanceof Error ? err.message : "Failed to load moves");
      setMoves(null);
    } finally {
      setMovesLoading(false);
    }
  }, []);

  const loadGrowth = useCallback(async () => {
    setGrowthLoading(true);
    setGrowthError(null);
    try {
      const summary = await fetchAgentSummary();
      setGrowth(summary.agent);
    } catch (err) {
      setGrowthError(err instanceof Error ? err.message : "Failed to load agent growth");
      setGrowth(null);
    } finally {
      setGrowthLoading(false);
    }
  }, []);

  const loadHistory = useCallback(async () => {
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const data = await fetchJson<TaskListResponse>("/api/tasks?limit=50&offset=0");
      setTasks(data.tasks);
    } catch (err) {
      setHistoryError(err instanceof Error ? err.message : "Failed to load task history");
      setTasks([]);
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadHistory();
    void loadGrowth();
    void loadMoves();
  }, [loadHistory, loadGrowth, loadMoves]);

  function toggleMoveSelection(skillId: string) {
    setSelectedMoveIds((prev) => {
      if (prev.includes(skillId)) {
        return prev.filter((id) => id !== skillId);
      }
      if (prev.length >= selectionCap) {
        return prev;
      }
      return [...prev, skillId];
    });
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    const trimmed = prompt.trim();
    if (!trimmed || submitting) return;

    setSubmitting(true);
    setSubmitError(null);
    setLatestResult(null);
    setEvaluationFailed(false);

    try {
      const payload: { prompt: string; skill_ids?: string[] } = { prompt: trimmed };
      if (selectedMoveIds.length > 0) {
        payload.skill_ids = selectedMoveIds;
      }

      const submit = await fetchJson<TaskSubmitResponse>("/api/tasks", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      const history = await fetchJson<TaskListResponse>("/api/tasks?limit=50&offset=0");
      setTasks(history.tasks);

      const task =
        history.tasks.find((item) => item.id === submit.task_id) ?? null;
      setLatestResult(task);
      setExpandedId(submit.task_id);

      const failed =
        submit.attempt_status === "unscorable" ||
        submit.status === "unscorable" ||
        !task?.evaluation;
      setEvaluationFailed(failed);

      if (!task && submit.task_id) {
        setSubmitError(
          "Task completed but details could not be loaded. Check task history below.",
        );
      }

      await Promise.all([loadGrowth(), loadMoves()]);
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Task submission failed");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="battle-console">
      <header>
        <h1>Battle Console</h1>
        <p className="battle-console-lead">
          Submit prompts to your AgentMon, run the evaluation pipeline, and review scores, truth
          audits, and XP changes.
        </p>
      </header>

      <AgentGrowthPanel agent={growth} loading={growthLoading} error={growthError} />

      <form className="battle-prompt-panel" onSubmit={(e) => void handleSubmit(e)}>
        <label htmlFor="battle-prompt">Prompt</label>
        <textarea
          id="battle-prompt"
          rows={3}
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder="Ask your AgentMon to complete a task…"
          disabled={submitting}
        />
        <div className="battle-prompt-actions">
          <button type="submit" className="btn-primary" disabled={submitting || !prompt.trim()}>
            {submitting ? "Evaluating…" : "Submit"}
          </button>
          {submitting && (
            <span className="battle-loading-msg" role="status">
              Evaluating… this may take 10–30 seconds
            </span>
          )}
        </div>
      </form>

      <section
        className="battle-moves-panel"
        aria-label="Move selection"
        data-testid="battle-move-panel"
      >
        <div className="battle-moves-head">
          <h2 className="battle-moves-title">Moves</h2>
          <span className="battle-moves-count" data-testid="battle-move-selected-count">
            {selectedMoveIds.length} / {selectionCap} selected
          </span>
        </div>
        <p className="battle-moves-lead">
          Select moves to equip for this battle. Suggestions are optional—check a move to equip
          it. Usage stats are telemetry only—not mastery.
        </p>
        {!movesLoading && !movesError && moveRecommendations.length > 0 && (
          <section
            className="battle-moves-suggested"
            aria-label="Suggested moves"
            data-testid="battle-move-suggestions"
          >
            <h3 className="battle-moves-suggested-title">Suggested moves</h3>
            <p className="battle-moves-suggested-lead">
              Based on your prompt—not auto-selected. You still choose what to equip.
            </p>
            <ul className="battle-moves-suggested-list">
              {moveRecommendations.map((item) => {
                const skill = (moves?.skills ?? []).find((entry) => entry.id === item.skillId);
                if (!skill) {
                  return null;
                }
                return (
                  <li key={skill.id} className="battle-move-suggestion-item">
                    <span className="battle-move-suggestion-name">{skill.name}</span>
                    <ul className="battle-move-suggestion-reasons">
                      {item.reasons.map((reason) => (
                        <li key={reason}>{reason}</li>
                      ))}
                    </ul>
                  </li>
                );
              })}
            </ul>
          </section>
        )}
        {movesLoading && (
          <p className="battle-moves-state" role="status">
            Loading available moves…
          </p>
        )}
        {!movesLoading && movesError && (
          <p className="battle-moves-state battle-moves-error" role="status">
            {movesError}
          </p>
        )}
        {!movesLoading && !movesError && (moves?.skills.length ?? 0) === 0 && (
          <p className="battle-moves-state">No moves available to equip.</p>
        )}
        {!movesLoading && !movesError && (moves?.skills.length ?? 0) > 0 && (
          <>
            <h3 className="battle-moves-available-title">Available moves</h3>
            <ul className="battle-moves-list">
              {orderedSkills.map((skill) => (
                <BattleMoveOption
                  key={skill.id}
                  skill={skill}
                  checked={selectedMoveIds.includes(skill.id)}
                  suggested={moveRecommendationReasons.has(skill.id)}
                  suggestionReasons={moveRecommendationReasons.get(skill.id) ?? []}
                  disabled={
                    submitting ||
                    (!selectedMoveIds.includes(skill.id) &&
                      selectedMoveIds.length >= selectionCap)
                  }
                  onToggle={() => toggleMoveSelection(skill.id)}
                />
              ))}
            </ul>
          </>
        )}
      </section>

      {submitError && (
        <div className="alert alert-error" role="alert">
          <strong>Submission error</strong>
          <p>{submitError}</p>
        </div>
      )}

      {historyError && (
        <div className="alert alert-error" role="alert">
          <strong>History error</strong>
          <p>{historyError}</p>
        </div>
      )}

      {latestResult && (
        <section className="battle-result-section" aria-live="polite">
          <h2>Latest result</h2>
          <ResultCard task={latestResult} evaluationFailed={evaluationFailed} />
        </section>
      )}

      <TaskHistoryList
        tasks={tasks}
        loading={historyLoading}
        expandedId={expandedId}
        onExpandedChange={setExpandedId}
      />
    </section>
  );
}

function BattleMoveOption({
  skill,
  checked,
  disabled,
  suggested = false,
  suggestionReasons = [],
  onToggle,
}: {
  skill: MoveSkill;
  checked: boolean;
  disabled: boolean;
  suggested?: boolean;
  suggestionReasons?: string[];
  onToggle: () => void;
}) {
  return (
    <li
      className={`battle-move-item${suggested ? " battle-move-item--suggested" : ""}`}
      data-suggested={suggested ? "true" : "false"}
    >
      <label className="battle-move-label">
        <input
          type="checkbox"
          checked={checked}
          disabled={disabled}
          onChange={onToggle}
          data-testid={`battle-move-${skill.id}`}
        />
        <span className="battle-move-body">
          <span className="battle-move-name">
            {skill.name}
            {suggested && (
              <span className="battle-move-suggested-badge" data-testid={`battle-move-suggested-${skill.id}`}>
                Suggested
              </span>
            )}
          </span>
          <span className="battle-move-purpose">{skill.purpose}</span>
          {suggested && suggestionReasons.length > 0 && (
            <ul
              className="battle-move-suggestion-reasons battle-move-suggestion-reasons--inline"
              data-testid={`battle-move-reasons-${skill.id}`}
            >
              {suggestionReasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          )}
          <span className="battle-move-meta">
            <span className="battle-move-domain">{skill.domain}</span>
            <span className="battle-move-status">{skill.status}</span>
          </span>
          <span className="battle-move-usage" data-testid={`battle-move-usage-${skill.id}`}>
            Uses {skill.usage.usage_count} · Helped {skill.usage.helped_count} · Hurt{" "}
            {skill.usage.hurt_count} · Irrelevant {skill.usage.irrelevant_count}
          </span>
        </span>
      </label>
    </li>
  );
}
