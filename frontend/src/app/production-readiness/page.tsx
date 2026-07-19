"use client";

import { useEffect, useState } from "react";

import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import { PixelButton, PixelPanel } from "@/components/pixel";
import {
  fetchProductionReleaseReadiness,
  postProductionReleaseAudit,
  type ProductionReleaseReadiness,
} from "@/lib/api";

import "../operator-pages.css";

export default function ProductionReadinessPage() {
  const [data, setData] = useState<ProductionReleaseReadiness | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [auditFp, setAuditFp] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const ready = await fetchProductionReleaseReadiness();
        if (!cancelled) setData(ready);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  if (error) return <ErrorState message={error} />;
  if (!data) return <LoadingState message="Loading production readiness…" />;

  const blockers = data.open_blockers ?? {};

  return (
    <section className="page-stack operator-page" data-testid="production-readiness-page">
      <h1>Production Readiness</h1>
      <p data-testid="production-readiness-notice">{data.notice}</p>

      <PixelPanel title="Release verdict" testId="production-readiness-verdict">
        <dl className="operator-dl">
          <div>
            <dt>Release version</dt>
            <dd data-testid="pr-version">{data.release_version}</dd>
          </div>
          <div>
            <dt>Source commit</dt>
            <dd data-testid="pr-commit">{data.source_commit}</dd>
          </div>
          <div>
            <dt>Coverage</dt>
            <dd data-testid="pr-coverage">{data.coverage_percent}%</dd>
          </div>
          <div>
            <dt>Overall verdict</dt>
            <dd data-testid="pr-decision">{data.decision?.decision}</dd>
          </div>
          <div>
            <dt>D-117 disposition</dt>
            <dd data-testid="pr-d117">{data.d117?.disposition}</dd>
          </div>
          <div>
            <dt>Open blockers</dt>
            <dd data-testid="pr-blockers">
              P0={blockers.P0 ?? 0} P1={blockers.P1 ?? 0} P2={blockers.P2 ?? 0} P3={blockers.P3 ?? 0}
            </dd>
          </div>
        </dl>
      </PixelPanel>

      <PixelPanel title="Governance" testId="production-readiness-governance">
        <p className="muted">
          Forbidden: waive blocker, mark validated, ignore human gate, ignore restore failure,
          ignore D-117, make authority permanent, create release despite blocker.
        </p>
        <PixelButton
          testId="pr-freeze-audit"
          onClick={() => {
            void postProductionReleaseAudit()
              .then((r) => setAuditFp(String(r.audit?.fingerprint ?? "")))
              .catch((err) => setError(err instanceof Error ? err.message : String(err)));
          }}
        >
          Freeze readiness audit
        </PixelButton>
        {auditFp ? <p data-testid="pr-audit-fp">Audit fingerprint: {auditFp}</p> : null}
      </PixelPanel>
    </section>
  );
}
