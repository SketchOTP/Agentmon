"use client";

import { useCallback, useEffect, useState } from "react";

import ResultCard from "@/components/ResultCard";
import TaskHistoryList from "@/components/TaskHistoryList";
import {
  type TaskHistoryItem,
  type TaskListResponse,
  type TaskSubmitResponse,
  fetchJson,
} from "@/lib/api";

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
  }, [loadHistory]);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    const trimmed = prompt.trim();
    if (!trimmed || submitting) return;

    setSubmitting(true);
    setSubmitError(null);
    setLatestResult(null);
    setEvaluationFailed(false);

    try {
      const submit = await fetchJson<TaskSubmitResponse>("/api/tasks", {
        method: "POST",
        body: JSON.stringify({ prompt: trimmed }),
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
