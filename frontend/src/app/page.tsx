"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import BrainHealthPanel from "@/components/BrainHealthPanel";
import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import HubScene from "@/components/hub/HubScene";
import TrainerCard from "@/components/hub/TrainerCard";
import { PixelPanel } from "@/components/pixel";
import {
  type AgentSummaryResponse,
  type BrainHealthResponse,
  type LivingStateResponse,
  type ProductionReleaseReadiness,
  type TaskHistoryItem,
  type TaskListResponse,
  fetchAgentSummary,
  fetchBrainHealth,
  fetchJson,
  fetchLivingState,
  fetchProductionReleaseReadiness,
} from "@/lib/api";
import { hubMenuRoutes } from "@/lib/hubRoutes";

function hubMenuTestId(href: string): string {
  return `hub-menu-${href.replace(/^\//, "").replace(/\//g, "-")}`;
}

export default function HomePage() {
  const [summary, setSummary] = useState<AgentSummaryResponse | null>(null);
  const [livingState, setLivingState] = useState<LivingStateResponse | null>(null);
  const [brainHealth, setBrainHealth] = useState<BrainHealthResponse | null>(null);
  const [readiness, setReadiness] = useState<ProductionReleaseReadiness | null>(null);
  const [tasks, setTasks] = useState<TaskHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [livingStateError, setLivingStateError] = useState<string | null>(null);
  const [brainHealthError, setBrainHealthError] = useState<string | null>(null);
  const [readinessError, setReadinessError] = useState<string | null>(null);
  const [tasksError, setTasksError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    setLivingStateError(null);
    setBrainHealthError(null);
    setReadinessError(null);
    setTasksError(null);
    try {
      setSummary(await fetchAgentSummary());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load agent summary");
      setSummary(null);
    } finally {
      setLoading(false);
    }
    try {
      setLivingState(await fetchLivingState());
    } catch (err) {
      setLivingStateError(err instanceof Error ? err.message : "Failed to load living state");
      setLivingState(null);
    }
    try {
      setBrainHealth(await fetchBrainHealth());
    } catch (err) {
      setBrainHealthError(err instanceof Error ? err.message : "Failed to load brain health");
      setBrainHealth(null);
    }
    try {
      setReadiness(await fetchProductionReleaseReadiness());
    } catch (err) {
      setReadinessError(
        err instanceof Error ? err.message : "Failed to load production readiness",
      );
      setReadiness(null);
    }
    try {
      const data = await fetchJson<TaskListResponse>("/api/tasks?limit=5&offset=0");
      setTasks(data.tasks ?? []);
    } catch (err) {
      setTasksError(err instanceof Error ? err.message : "Failed to load recent battles");
      setTasks([]);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const governanceWarnings = useMemo(() => {
    const warnings: string[] = [];
    if (readiness) {
      const decision = readiness.decision?.decision ?? "unknown";
      if (decision !== "go" && decision !== "release_ready") {
        warnings.push(`Production readiness: ${decision}`);
      }
      const blockers = readiness.open_blockers ?? {};
      const totalBlockers =
        (blockers.P0 ?? 0) +
        (blockers.P1 ?? 0) +
        (blockers.P2 ?? 0) +
        (blockers.P3 ?? 0);
      if (totalBlockers > 0) {
        warnings.push(
          `Open blockers P0=${blockers.P0 ?? 0} P1=${blockers.P1 ?? 0} P2=${blockers.P2 ?? 0} P3=${blockers.P3 ?? 0}`,
        );
      }
    }
    if (livingState?.risks_blockers?.length) {
      for (const risk of livingState.risks_blockers.slice(0, 3)) {
        warnings.push(risk.detail || risk.label || "Living state risk");
      }
    }
    return warnings;
  }, [readiness, livingState]);

  if (loading && !summary) {
    return <LoadingState message="Loading home dashboard…" />;
  }
  if (error && !summary) {
    return <ErrorState message={error} onRetry={() => void reload()} />;
  }
  if (!summary?.agent) {
    return (
      <EmptyState
        title="No AgentMon yet"
        message="Complete onboarding to birth your AgentMon, then return here for the dashboard overview."
      />
    );
  }

  const agent = summary.agent;
  const avatarUrl = livingState?.current_form?.avatar_image_path ?? null;

  return (
    <section className="page-stack hub-page" data-testid="home-page">
      <header className="hub-page-header">
        <h1>World Hub</h1>
        <p className="muted">
          Explore the AgentMon world map, trainer stats, recent battles, and governance at a glance.
        </p>
      </header>

      <div className="hub-page-layout">
        <HubScene avatarUrl={avatarUrl} />

        <aside className="hub-page-sidebar">
          <TrainerCard
            name={agent.name}
            level={agent.level}
            totalXp={agent.total_xp}
            stage={agent.evolution_stage}
            xpToNext={agent.xp_to_next_level}
          />
        </aside>
      </div>

      <nav className="hub-game-menu action-row" data-testid="hub-game-menu" aria-label="Game menu">
        {hubMenuRoutes().map((route) => {
          const testId =
            route.href === "/battle-console" ? "home-link-battle-console" : hubMenuTestId(route.href);
          return (
            <Link
              key={route.href}
              href={route.href}
              className="pixel-btn pixel-btn-ghost hub-game-menu-link"
              data-testid={testId}
            >
              {route.label}
            </Link>
          );
        })}
      </nav>

      {(readinessError || governanceWarnings.length > 0) && (
        <PixelPanel title="Governance warnings" testId="home-governance-warnings">
          {readinessError ? <ErrorState message={readinessError} /> : null}
          {governanceWarnings.length === 0 && !readinessError ? (
            <p className="muted">No active governance warnings.</p>
          ) : (
            <ul>
              {governanceWarnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          )}
        </PixelPanel>
      )}

      {livingStateError ? <ErrorState message={livingStateError} /> : null}

      <BrainHealthPanel
        health={brainHealth}
        loading={!brainHealth && !brainHealthError}
        error={brainHealthError}
        compact
      />

      <PixelPanel title="Recent battles" testId="home-recent-battles">
        {tasksError ? <ErrorState message={tasksError} /> : null}
        {!tasksError && tasks.length === 0 ? (
          <EmptyState
            title="No battles yet"
            message="Submit a prompt in Battle Console to run your first evaluation."
          />
        ) : null}
        {!tasksError && tasks.length > 0 ? (
          <ul>
            {tasks.map((task) => (
              <li key={task.id} data-testid={`home-battle-${task.id}`}>
                <strong>{task.status}</strong> — {task.user_prompt.slice(0, 120)}
                {task.user_prompt.length > 120 ? "…" : ""}
                {task.xp_delta != null ? ` · XP ${task.xp_delta >= 0 ? "+" : ""}${task.xp_delta}` : ""}
              </li>
            ))}
          </ul>
        ) : null}
      </PixelPanel>
    </section>
  );
}
