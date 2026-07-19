"use client";

import { useCallback, useEffect, useState } from "react";

import AvatarEvolutionGenomePanel from "@/components/AvatarEvolutionGenomePanel";
import AvatarEvolutionImagePanel from "@/components/AvatarEvolutionImagePanel";
import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import { PixelPanel, TypeBadge } from "@/components/pixel";
import {
  type AgentSummaryResponse,
  type AvatarEvolutionGenomeReviewResponse,
  type AvatarEvolutionImageReviewResponse,
  fetchAgentSummary,
  runAvatarEvolutionGenomeReview,
  runAvatarEvolutionImageReview,
} from "@/lib/api";

import "./avatar-studio.css";

export default function AvatarStudioPage() {
  const [summary, setSummary] = useState<AgentSummaryResponse | null>(null);
  const [avatarGenomeReview, setAvatarGenomeReview] =
    useState<AvatarEvolutionGenomeReviewResponse | null>(null);
  const [avatarImageReview, setAvatarImageReview] =
    useState<AvatarEvolutionImageReviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [panelError, setPanelError] = useState<string | null>(null);
  const [avatarGenomeReviewing, setAvatarGenomeReviewing] = useState(false);
  const [avatarImageReviewing, setAvatarImageReviewing] = useState(false);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setSummary(await fetchAgentSummary());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load agent summary");
      setSummary(null);
    } finally {
      setLoading(false);
    }
  }, []);

  const handleAvatarGenomeReview = useCallback(async () => {
    setAvatarGenomeReviewing(true);
    setPanelError(null);
    try {
      setAvatarGenomeReview(await runAvatarEvolutionGenomeReview());
    } catch (err) {
      setPanelError(
        err instanceof Error ? err.message : "Failed to review avatar genome evolution",
      );
    } finally {
      setAvatarGenomeReviewing(false);
    }
  }, []);

  const handleAvatarImageReview = useCallback(async () => {
    setAvatarImageReviewing(true);
    setPanelError(null);
    try {
      setAvatarImageReview(await runAvatarEvolutionImageReview());
    } catch (err) {
      setPanelError(
        err instanceof Error ? err.message : "Failed to review avatar evolution image",
      );
    } finally {
      setAvatarImageReviewing(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  if (loading && !summary) {
    return <LoadingState message="Loading avatar studio…" />;
  }
  if (error && !summary) {
    return <ErrorState message={error} onRetry={() => void reload()} />;
  }
  if (!summary) {
    return (
      <EmptyState
        title="No avatar profile"
        message="Birth your AgentMon via onboarding before using Avatar Studio."
      />
    );
  }

  const cert = summary.birth_certificate;

  return (
    <section className="page-stack avatar-studio-page" data-testid="avatar-studio-page">
      <h1>Avatar Studio</h1>
      <p className="muted">Review avatar genome evolution and image regeneration governance.</p>

      <PixelPanel title="Agent identity" testId="avatar-studio-identity">
        <TypeBadge label={summary.agent.evolution_stage} tone="accent" />
        <h2 className="avatar-studio-name">{summary.agent.name}</h2>
        {cert ? (
          <dl className="summary-trait-grid">
            <div>
              <dt>Species</dt>
              <dd>{cert.species}</dd>
            </div>
            <div>
              <dt>Nature</dt>
              <dd>{cert.nature}</dd>
            </div>
            <div>
              <dt>Starting type</dt>
              <dd>{cert.starting_type}</dd>
            </div>
            <div>
              <dt>Born</dt>
              <dd>{cert.born_date}</dd>
            </div>
          </dl>
        ) : (
          <EmptyState
            title="No birth certificate"
            message="Origin onboarding has not completed yet — birth metadata will appear here after birth."
          />
        )}
      </PixelPanel>

      {panelError ? <ErrorState message={panelError} /> : null}

      <PixelPanel title="Genome evolution" testId="avatar-studio-genome">
        <AvatarEvolutionGenomePanel
          review={avatarGenomeReview}
          onReview={() => void handleAvatarGenomeReview()}
          reviewing={avatarGenomeReviewing}
        />
      </PixelPanel>

      <PixelPanel title="Image evolution" testId="avatar-studio-image">
        <AvatarEvolutionImagePanel
          review={avatarImageReview}
          onReview={() => void handleAvatarImageReview()}
          reviewing={avatarImageReviewing}
        />
      </PixelPanel>
    </section>
  );
}
