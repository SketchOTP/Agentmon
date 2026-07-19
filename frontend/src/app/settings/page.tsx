"use client";

import { useEffect, useState } from "react";

import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import { fetchProductionReleaseReadiness, type ProductionReleaseReadiness } from "@/lib/api";

export default function SettingsPage() {
  const [readiness, setReadiness] = useState<ProductionReleaseReadiness | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await fetchProductionReleaseReadiness();
        if (!cancelled) setReadiness(data);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  if (error && !readiness) {
    return <ErrorState message={error} />;
  }
  if (!readiness) {
    return <LoadingState message="Loading settings…" />;
  }

  const decision = readiness.decision?.decision ?? "unknown";
  const degraded = decision !== "go" && decision !== "release_ready";

  return (
    <section className="page-stack" data-testid="settings-page">
      <h1>Settings</h1>
      <p className="muted">
        Theme selection uses the toggle in the dashboard header. Data directory and provider
        configuration are managed in Provider Lab — there are no duplicate controls here.
      </p>

      <article className="summary-panel" data-testid="settings-release-status">
        <h2>Production readiness</h2>
        {degraded ? (
          <p role="alert" data-testid="settings-degraded">
            Degraded: release decision is <strong>{decision}</strong>. Review{" "}
            <a href="/production-readiness">Production Readiness</a> before changing providers or
            restoring data.
          </p>
        ) : (
          <p data-testid="settings-healthy">Release decision: {decision}</p>
        )}
        <p className="muted">{readiness.notice}</p>
      </article>

      <article className="summary-panel">
        <h2>Related pages</h2>
        <ul className="action-row">
          <li>
            <a href="/provider-lab">Provider Lab</a> — data directory, providers, evaluator config
          </li>
          <li>
            <a href="/permissions">Permissions</a> — operator and agent scope grants
          </li>
          <li>
            <a href="/backup-restore">Backup / Restore</a> — governed data exports
          </li>
          <li>
            <a href="/onboarding">Onboarding</a> — Origin Sequence for new AgentMon birth
          </li>
        </ul>
      </article>
    </section>
  );
}
