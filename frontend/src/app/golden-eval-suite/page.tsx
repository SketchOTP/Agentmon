"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import ErrorState from "@/components/ErrorState";
import GoldenEvalRemediationPanel from "@/components/GoldenEvalRemediationPanel";
import GoldenEvalRunsPanel from "@/components/GoldenEvalRunsPanel";
import LoadingState from "@/components/LoadingState";
import {
  type GoldenEvalRemediationCampaignListResponse,
  type GoldenEvalRunListResponse,
  fetchGoldenEvalRemediationCampaigns,
  fetchGoldenEvalRuns,
} from "@/lib/api";

import "../operator-pages.css";

export default function GoldenEvalSuitePage() {
  const [goldenEvalRuns, setGoldenEvalRuns] = useState<GoldenEvalRunListResponse | null>(null);
  const [goldenEvalRemediation, setGoldenEvalRemediation] =
    useState<GoldenEvalRemediationCampaignListResponse | null>(null);
  const [runsLoading, setRunsLoading] = useState(true);
  const [remediationLoading, setRemediationLoading] = useState(true);
  const [runsError, setRunsError] = useState<string | null>(null);
  const [remediationError, setRemediationError] = useState<string | null>(null);

  const reloadRuns = useCallback(async () => {
    setRunsLoading(true);
    setRunsError(null);
    try {
      setGoldenEvalRuns(await fetchGoldenEvalRuns({ limit: 10 }));
    } catch (err) {
      setRunsError(err instanceof Error ? err.message : "Failed to load Golden Eval runs");
      setGoldenEvalRuns(null);
    } finally {
      setRunsLoading(false);
    }
  }, []);

  const reloadRemediation = useCallback(async () => {
    setRemediationLoading(true);
    setRemediationError(null);
    try {
      setGoldenEvalRemediation(await fetchGoldenEvalRemediationCampaigns({ limit: 10 }));
    } catch (err) {
      setRemediationError(
        err instanceof Error ? err.message : "Failed to load remediation campaigns",
      );
      setGoldenEvalRemediation(null);
    } finally {
      setRemediationLoading(false);
    }
  }, []);

  const reload = useCallback(async () => {
    await Promise.all([reloadRuns(), reloadRemediation()]);
  }, [reloadRuns, reloadRemediation]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const remediationSourceRunId = useMemo(() => {
    const failed = goldenEvalRuns?.runs?.find(
      (run) => run.benchmark_passed === false || (run.case_counts?.failed ?? 0) > 0,
    );
    return failed?.run_id ?? goldenEvalRuns?.runs?.[0]?.run_id ?? null;
  }, [goldenEvalRuns]);

  if (runsLoading && remediationLoading && !goldenEvalRuns && !goldenEvalRemediation) {
    return <LoadingState message="Loading Golden Eval suite…" />;
  }

  return (
    <section className="page-stack operator-page" data-testid="golden-eval-suite-page">
      <h1>Golden Eval Suite</h1>
      <p className="muted page-lead">
        Governed Golden Eval runs and remediation campaigns for release-grade evaluation evidence.
      </p>

      {runsError && !goldenEvalRuns ? <ErrorState message={runsError} onRetry={() => void reloadRuns()} /> : null}
      {remediationError && !goldenEvalRemediation ? (
        <ErrorState message={remediationError} onRetry={() => void reloadRemediation()} />
      ) : null}

      <GoldenEvalRunsPanel
        data={goldenEvalRuns}
        loading={runsLoading}
        error={runsError}
        onRefresh={() => void reloadRuns()}
      />

      <GoldenEvalRemediationPanel
        data={goldenEvalRemediation}
        loading={remediationLoading}
        error={remediationError}
        onRefresh={() => void reloadRemediation()}
        defaultSourceRunId={remediationSourceRunId}
      />
    </section>
  );
}
