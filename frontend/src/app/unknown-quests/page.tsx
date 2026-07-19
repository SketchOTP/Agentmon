"use client";

import { useCallback, useEffect, useState } from "react";

import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import { PixelPanel } from "@/components/pixel";
import {
  type ResearchResolveResponse,
  type UnknownQuestItem,
  type UnknownQuestListResponse,
  fetchUnknownQuests,
  resolveUnknownQuest,
} from "@/lib/api";

import "./quests.css";

function statusClass(status: string): string {
  switch (status) {
    case "queued":
      return "quest-status-queued";
    case "researching":
      return "quest-status-researching";
    case "resolved":
      return "quest-status-resolved";
    case "failed":
      return "quest-status-failed";
    default:
      return "quest-status-default";
  }
}

export default function UnknownQuestsPage() {
  const [quests, setQuests] = useState<UnknownQuestItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [resolvingId, setResolvingId] = useState<string | null>(null);
  const [resolveMessage, setResolveMessage] = useState<string | null>(null);

  const loadQuests = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data: UnknownQuestListResponse = await fetchUnknownQuests();
      setQuests(data.unknowns);
      if (!selectedId && data.unknowns.length > 0) {
        setSelectedId(data.unknowns[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load unknown quests");
      setQuests([]);
    } finally {
      setLoading(false);
    }
  }, [selectedId]);

  useEffect(() => {
    void loadQuests();
  }, [loadQuests]);

  const selected = quests.find((quest) => quest.id === selectedId) ?? null;

  async function handleResolve(unknownId: string) {
    if (resolvingId) return;
    setResolvingId(unknownId);
    setResolveMessage(null);
    try {
      const result: ResearchResolveResponse = await resolveUnknownQuest(unknownId);
      setResolveMessage(result.message || `Status: ${result.status}`);
      await loadQuests();
      setSelectedId(unknownId);
    } catch (err) {
      setResolveMessage(err instanceof Error ? err.message : "Research failed");
    } finally {
      setResolvingId(null);
    }
  }

  return (
    <section className="unknown-quests">
      <header className="quests-header">
        <h1>Unknown Quests</h1>
        <p className="quests-lead">
          Research queue for extracted unknowns. Resolve a quest to run the Research Agent,
          Evaluator, and Knowledge Graph Evaluator pipeline.
        </p>
      </header>

      {error && <ErrorState message={error} onRetry={() => void loadQuests()} />}
      {resolveMessage && <p className="quests-resolve-msg">{resolveMessage}</p>}

      <div className="quests-layout">
        <PixelPanel title="Quest Board" testId="quest-queue-panel" className="quest-queue-panel">
          <div className="quest-queue-head">
            <span className="quest-count">{quests.length} queued</span>
          </div>

          {loading && <LoadingState message="Loading quests…" />}

          {!loading && quests.length === 0 && (
            <EmptyState
              title="Quest board is clear"
              message="No unknown quests yet. Submit a battle to extract unknowns from task outcomes."
            />
          )}

          <ul className="quest-list">
            {quests.map((quest) => (
              <li key={quest.id}>
                <button
                  type="button"
                  className={`quest-card ${selectedId === quest.id ? "quest-card-active" : ""}`}
                  onClick={() => setSelectedId(quest.id)}
                >
                  <span className={`quest-status-pill ${statusClass(quest.status)}`}>
                    {quest.status}
                  </span>
                  <strong className="quest-type">{quest.unknown_type}</strong>
                  <p className="quest-desc">{quest.description}</p>
                  <span className="quest-meta">
                    {quest.priority} · {quest.researchable ? "researchable" : "blocked"}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </PixelPanel>

        <PixelPanel title="Quest details" testId="quest-detail-panel" className="quest-detail-panel">
          {!selected && !loading && (
            <EmptyState
              title="Pick a quest"
              message="Select a quest from the board to inspect research details and resolve it."
            />
          )}

          {selected && (
            <>
              <div className="quest-detail-head">
                <div>
                  <span className={`quest-status-pill ${statusClass(selected.status)}`}>
                    {selected.status}
                  </span>
                  <h2>{selected.unknown_type}</h2>
                  <p className="quest-detail-desc">{selected.description}</p>
                </div>
                {selected.researchable && selected.status !== "resolved" && (
                  <button
                    type="button"
                    className="quest-resolve-btn"
                    disabled={resolvingId === selected.id || selected.status === "researching"}
                    onClick={() => void handleResolve(selected.id)}
                  >
                    {resolvingId === selected.id ? "Researching…" : "Resolve Quest (+15 XP)"}
                  </button>
                )}
              </div>

              {selected.research ? (
                <div className="research-details">
                  <section className="research-block">
                    <h3>Explanation</h3>
                    <p>{selected.research.explanation}</p>
                  </section>
                  <section className="research-block">
                    <h3>Summary</h3>
                    <p>{selected.research.summary}</p>
                    <span className="research-confidence">
                      Confidence: {selected.research.confidence}
                    </span>
                  </section>
                  {selected.research.claims.length > 0 && (
                    <section className="research-block">
                      <h3>Knowledge Claims</h3>
                      <ul className="claim-list">
                        {selected.research.claims.map((claim, index) => (
                          <li key={`${claim.claim_text}-${index}`}>
                            <strong>{claim.confidence}</strong> — {claim.claim_text}
                          </li>
                        ))}
                      </ul>
                    </section>
                  )}
                  {selected.research.sources.length > 0 && (
                    <section className="research-block">
                      <h3>Sources</h3>
                      <ul className="source-list">
                        {selected.research.sources.map((source, index) => (
                          <li key={`${source.title}-${index}`}>
                            <strong>{source.source_type}</strong> — {source.title}
                            {source.url ? (
                              <>
                                {" "}
                                <a href={source.url} target="_blank" rel="noreferrer">
                                  {source.url}
                                </a>
                              </>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    </section>
                  )}
                </div>
              ) : (
                <EmptyState
                  title="Research not started"
                  message="No research committed yet. Resolve this quest to populate claims and sources."
                />
              )}
            </>
          )}
        </PixelPanel>
      </div>
    </section>
  );
}
