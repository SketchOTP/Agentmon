"use client";

import { useCallback, useEffect, useState } from "react";

import AgentGrowthPanel from "@/components/AgentGrowthPanel";
import ErrorState from "@/components/ErrorState";
import EvolutionGovernancePanel from "@/components/EvolutionGovernancePanel";
import EvolutionReadinessPanel from "@/components/EvolutionReadinessPanel";
import EvolutionSignalIntegrationPanel from "@/components/EvolutionSignalIntegrationPanel";
import LoadingState from "@/components/LoadingState";
import { PixelPanel } from "@/components/pixel";
import {
  type AgentProfile,
  type AvatarEvolutionGenomeReviewResponse,
  type AvatarEvolutionImageReviewResponse,
  type EvolutionReadinessResponse,
  type EvolutionReviewResponse,
  type EvolutionSignalIntegrationAuditResponse,
  fetchAgentSummary,
  fetchEvolutionReadiness,
  fetchEvolutionSignalIntegrationAudit,
  runAvatarEvolutionGenomeReview,
  runAvatarEvolutionImageReview,
  runEvolutionReview,
} from "@/lib/api";

import "./evolution-lab.css";

export default function EvolutionLabPage() {
  const [agent, setAgent] = useState<AgentProfile | null>(null);
  const [readiness, setReadiness] = useState<EvolutionReadinessResponse | null>(null);
  const [signalIntegrationAudit, setSignalIntegrationAudit] =
    useState<EvolutionSignalIntegrationAuditResponse | null>(null);
  const [evolutionReview, setEvolutionReview] = useState<EvolutionReviewResponse | null>(null);
  const [avatarGenomeReview, setAvatarGenomeReview] =
    useState<AvatarEvolutionGenomeReviewResponse | null>(null);
  const [avatarImageReview, setAvatarImageReview] =
    useState<AvatarEvolutionImageReviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [readinessLoading, setReadinessLoading] = useState(true);
  const [signalLoading, setSignalLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [readinessError, setReadinessError] = useState<string | null>(null);
  const [signalError, setSignalError] = useState<string | null>(null);
  const [evolutionReviewing, setEvolutionReviewing] = useState(false);
  const [avatarGenomeReviewing, setAvatarGenomeReviewing] = useState(false);
  const [avatarImageReviewing, setAvatarImageReviewing] = useState(false);

  const reload = useCallback(async () => {
    setLoading(true);
    setReadinessLoading(true);
    setSignalLoading(true);
    setError(null);
    setReadinessError(null);
    setSignalError(null);
    try {
      const summary = await fetchAgentSummary();
      setAgent(summary.agent);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load agent summary");
      setAgent(null);
    } finally {
      setLoading(false);
    }
    try {
      setReadiness(await fetchEvolutionReadiness());
    } catch (err) {
      setReadinessError(
        err instanceof Error ? err.message : "Failed to load evolution readiness",
      );
      setReadiness(null);
    } finally {
      setReadinessLoading(false);
    }
    try {
      setSignalIntegrationAudit(await fetchEvolutionSignalIntegrationAudit());
    } catch (err) {
      setSignalError(
        err instanceof Error ? err.message : "Failed to load evolution signal integration audit",
      );
      setSignalIntegrationAudit(null);
    } finally {
      setSignalLoading(false);
    }
  }, []);

  const handleEvolutionReview = useCallback(async () => {
    setEvolutionReviewing(true);
    try {
      const review = await runEvolutionReview();
      setEvolutionReview(review);
      if (review.evolved) {
        const summary = await fetchAgentSummary();
        setAgent(summary.agent);
      }
      setReadiness(await fetchEvolutionReadiness());
    } catch (err) {
      setReadinessError(
        err instanceof Error ? err.message : "Failed to run evolution review",
      );
    } finally {
      setEvolutionReviewing(false);
    }
  }, []);

  const handleAvatarGenomeReview = useCallback(async () => {
    setAvatarGenomeReviewing(true);
    try {
      setAvatarGenomeReview(await runAvatarEvolutionGenomeReview());
    } catch (err) {
      setReadinessError(
        err instanceof Error ? err.message : "Failed to review avatar genome evolution",
      );
    } finally {
      setAvatarGenomeReviewing(false);
    }
  }, []);

  const handleAvatarImageReview = useCallback(async () => {
    setAvatarImageReviewing(true);
    try {
      setAvatarImageReview(await runAvatarEvolutionImageReview());
    } catch (err) {
      setReadinessError(
        err instanceof Error ? err.message : "Failed to review avatar evolution image",
      );
    } finally {
      setAvatarImageReviewing(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  if (loading && !agent) {
    return <LoadingState message="Loading evolution lab…" />;
  }
  if (error && !agent) {
    return <ErrorState message={error} onRetry={() => void reload()} />;
  }

  return (
    <section className="page-stack evolution-lab-page" data-testid="evolution-lab-page">
      <h1>Evolution Lab</h1>
      <p className="muted">
        Inspect evolution readiness, governance gates, and signal integration before stage changes.
      </p>

      <PixelPanel title="Growth overview" testId="evolution-lab-growth">
        <AgentGrowthPanel
          agent={agent}
          readiness={readiness}
          evolutionReview={evolutionReview}
          avatarGenomeReview={avatarGenomeReview}
          avatarImageReview={avatarImageReview}
          readinessLoading={readinessLoading}
          readinessError={readinessError}
          onEvolutionReview={() => void handleEvolutionReview()}
          onAvatarGenomeReview={() => void handleAvatarGenomeReview()}
          onAvatarImageReview={() => void handleAvatarImageReview()}
          evolutionReviewing={evolutionReviewing}
          avatarGenomeReviewing={avatarGenomeReviewing}
          avatarImageReviewing={avatarImageReviewing}
          loading={loading}
          error={error}
        />
      </PixelPanel>

      <PixelPanel title="Evolution governance" testId="evolution-lab-governance">
        <EvolutionGovernancePanel
          readiness={readiness}
          review={evolutionReview}
          loading={readinessLoading}
          error={readinessError}
          onReview={() => void handleEvolutionReview()}
          reviewing={evolutionReviewing}
        />
      </PixelPanel>

      <PixelPanel title="Readiness signals" testId="evolution-lab-readiness">
        <EvolutionReadinessPanel
          readiness={readiness}
          loading={readinessLoading}
          error={readinessError}
        />
      </PixelPanel>

      <PixelPanel title="Signal integration" testId="evolution-lab-signals">
        <EvolutionSignalIntegrationPanel
          data={signalIntegrationAudit}
          loading={signalLoading}
          error={signalError}
        />
      </PixelPanel>
    </section>
  );
}
