"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import { PixelButton, PixelPanel } from "@/components/pixel";
import { type AuditLedgerItem, fetchAuditLedger } from "@/lib/api";

import "../operator-pages.css";
import "./ledger.css";

const PAGE_SIZE = 50;

type KindFilter = "all" | "xp_ledger" | "audit_log";

export default function AuditLedgerPage() {
  const [items, setItems] = useState<AuditLedgerItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [kindFilter, setKindFilter] = useState<KindFilter>("all");
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE);

  const loadLedger = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchAuditLedger(100);
      setItems(data.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit ledger");
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadLedger();
  }, [loadLedger]);

  const filtered = useMemo(() => {
    if (kindFilter === "all") return items;
    return items.filter((item) => item.event_kind === kindFilter);
  }, [items, kindFilter]);

  const visible = filtered.slice(0, visibleCount);
  const hasMore = visibleCount < filtered.length;
  const apiEmpty = !loading && !error && items.length === 0;
  const filterEmpty = !loading && !error && items.length > 0 && filtered.length === 0;

  return (
    <section className="audit-ledger operator-page">
      <header className="ledger-header">
        <h1>Audit Ledger</h1>
        <p className="ledger-lead page-lead">
          Append-only timeline merging XP ledger events and system audit logs, newest first.
        </p>
      </header>

      {!loading && !error && !apiEmpty && (
        <PixelPanel title="Filters" testId="audit-ledger-filters">
          <div className="ledger-filters" role="group" aria-label="Event type filter">
            {(["all", "xp_ledger", "audit_log"] as const).map((kind) => (
              <PixelButton
                key={kind}
                variant={kindFilter === kind ? "primary" : "ghost"}
                onClick={() => {
                  setKindFilter(kind);
                  setVisibleCount(PAGE_SIZE);
                }}
              >
                {kind === "all" ? "All events" : kind === "xp_ledger" ? "XP Ledger" : "System Audit"}
              </PixelButton>
            ))}
          </div>
        </PixelPanel>
      )}

      {loading && <LoadingState message="Loading audit ledger…" />}
      {!loading && error && <ErrorState message={error} onRetry={() => void loadLedger()} />}
      {apiEmpty && (
        <EmptyState
          title="Ledger is empty"
          message="No XP ledger entries or system audit logs have been recorded yet."
        />
      )}
      {filterEmpty && (
        <EmptyState
          title="No events for this filter"
          message="Ledger data exists, but nothing matches the selected event type. Try All events."
        />
      )}

      {!loading && !error && visible.length > 0 && (
        <PixelPanel title="Timeline" testId="audit-ledger-timeline">
          <ol className="ledger-timeline">
            {visible.map((item, index) => (
              <li key={ledgerKey(item, index)}>
                {item.event_kind === "xp_ledger" ? (
                  <XpLedgerCard item={item} />
                ) : (
                  <AuditLogCard item={item} />
                )}
              </li>
            ))}
          </ol>
          {hasMore ? (
            <div className="ledger-more">
              <PixelButton
                variant="ghost"
                onClick={() => setVisibleCount((count) => count + PAGE_SIZE)}
              >
                Show more ({filtered.length - visibleCount} remaining)
              </PixelButton>
            </div>
          ) : null}
        </PixelPanel>
      )}
    </section>
  );
}

function ledgerKey(item: AuditLedgerItem, index: number): string {
  if (item.event_kind === "xp_ledger" && item.xp_id) return `xp-${item.xp_id}`;
  if (item.event_kind === "audit_log" && item.audit_id != null) return `audit-${item.audit_id}`;
  return `${item.event_kind}-${item.timestamp}-${index}`;
}

function XpLedgerCard({ item }: { item: AuditLedgerItem }) {
  const delta = item.xp_delta ?? 0;
  const sign = delta >= 0 ? "+" : "";
  return (
    <article className="ledger-card ledger-card-xp">
      <div className="ledger-card-head">
        <span className="ledger-kind-badge ledger-kind-xp">XP Ledger</span>
        <time dateTime={item.timestamp}>{item.timestamp}</time>
      </div>
      <p className="ledger-xp-delta">
        {sign}
        {delta} XP
      </p>
      <dl className="ledger-fields">
        <div>
          <dt>event_type</dt>
          <dd>{item.event_type ?? "—"}</dd>
        </div>
        <div>
          <dt>agent_id</dt>
          <dd>{item.agent_id ?? "—"}</dd>
        </div>
        <div>
          <dt>task_id</dt>
          <dd>{item.task_id ?? "—"}</dd>
        </div>
        <div className="ledger-field-wide">
          <dt>reason</dt>
          <dd>{item.reason ?? "—"}</dd>
        </div>
      </dl>
    </article>
  );
}

function AuditLogCard({ item }: { item: AuditLedgerItem }) {
  const details =
    item.details && Object.keys(item.details).length > 0
      ? JSON.stringify(item.details, null, 2)
      : null;
  return (
    <article className="ledger-card ledger-card-audit">
      <div className="ledger-card-head">
        <span className="ledger-kind-badge ledger-kind-audit">System Audit</span>
        <time dateTime={item.timestamp}>{item.timestamp}</time>
      </div>
      <dl className="ledger-fields">
        <div>
          <dt>actor</dt>
          <dd>{item.actor ?? "—"}</dd>
        </div>
        <div>
          <dt>action</dt>
          <dd>{item.action ?? "—"}</dd>
        </div>
        <div>
          <dt>resource</dt>
          <dd>{item.resource ?? "—"}</dd>
        </div>
        <div>
          <dt>outcome</dt>
          <dd>{item.outcome ?? "—"}</dd>
        </div>
      </dl>
      {details ? (
        <details className="ledger-details">
          <summary>details</summary>
          <pre>{details}</pre>
        </details>
      ) : null}
    </article>
  );
}
