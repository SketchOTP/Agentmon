"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import { PixelPanel } from "@/components/pixel";
import {
  type KnowledgeDexClaim,
  type KnowledgeDexResponse,
  fetchKnowledgeDex,
} from "@/lib/api";

import "./knowledge.css";

type StatusFilter = "all" | "sourced" | "unsourced";

function claimStatus(claim: KnowledgeDexClaim): "sourced" | "unsourced" {
  return claim.sources.length > 0 ? "sourced" : "unsourced";
}

function confidenceClass(confidence: string): string {
  const value = confidence.toLowerCase();
  if (value.includes("high")) return "dex-badge-high";
  if (value.includes("low")) return "dex-badge-low";
  return "dex-badge-medium";
}

export default function KnowledgeDexPage() {
  const [claims, setClaims] = useState<KnowledgeDexClaim[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [domainFilter, setDomainFilter] = useState("all");
  const [confidenceFilter, setConfidenceFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");

  const loadDex = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data: KnowledgeDexResponse = await fetchKnowledgeDex();
      setClaims(data.claims);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load knowledge dex");
      setClaims([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDex();
  }, [loadDex]);

  const domains = useMemo(() => {
    const set = new Set(claims.map((claim) => claim.domain));
    return ["all", ...Array.from(set).sort()];
  }, [claims]);

  const confidences = useMemo(() => {
    const set = new Set(claims.map((claim) => claim.confidence));
    return ["all", ...Array.from(set).sort()];
  }, [claims]);

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return claims.filter((claim) => {
      if (domainFilter !== "all" && claim.domain !== domainFilter) return false;
      if (confidenceFilter !== "all" && claim.confidence !== confidenceFilter) return false;
      if (statusFilter !== "all" && claimStatus(claim) !== statusFilter) return false;
      if (!needle) return true;
      const haystack = [
        claim.claim_text,
        claim.domain,
        claim.confidence,
        ...claim.sources.map((s) => `${s.title} ${s.url} ${s.source_type}`),
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(needle);
    });
  }, [claims, search, domainFilter, confidenceFilter, statusFilter]);

  const apiEmpty = !loading && !error && claims.length === 0;
  const filterEmpty = !loading && !error && claims.length > 0 && filtered.length === 0;

  return (
    <section className="knowledge-dex">
      <header className="dex-header">
        <h1>Knowledge Dex</h1>
        <p className="dex-lead">
          Source-backed claims from the AgentMon Brain graph. Search and filter to inspect what the
          agent knows and where it came from.
        </p>
      </header>

      {!loading && !error && (
        <PixelPanel title="Search & filters" testId="knowledge-dex-toolbar">
          <div className="dex-toolbar">
          <label className="dex-search">
            <span className="dex-search-label">Search</span>
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Filter claims, domains, sources…"
            />
          </label>
          <label className="dex-filter">
            <span>Domain</span>
            <select value={domainFilter} onChange={(e) => setDomainFilter(e.target.value)}>
              {domains.map((domain) => (
                <option key={domain} value={domain}>
                  {domain}
                </option>
              ))}
            </select>
          </label>
          <label className="dex-filter">
            <span>Confidence</span>
            <select
              value={confidenceFilter}
              onChange={(e) => setConfidenceFilter(e.target.value)}
            >
              {confidences.map((confidence) => (
                <option key={confidence} value={confidence}>
                  {confidence}
                </option>
              ))}
            </select>
          </label>
          <label className="dex-filter">
            <span>Status</span>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as StatusFilter)}
            >
              <option value="all">all</option>
              <option value="sourced">sourced</option>
              <option value="unsourced">unsourced</option>
            </select>
          </label>
          </div>
        </PixelPanel>
      )}

      {loading && <LoadingState message="Loading knowledge dex…" />}
      {!loading && error && <ErrorState message={error} onRetry={() => void loadDex()} />}
      {apiEmpty && (
        <EmptyState
          title="Knowledge Dex is empty"
          message="No knowledge claims are stored yet. Resolve unknown quests or complete research to populate the dex."
        />
      )}
      {filterEmpty && (
        <EmptyState
          title="No matching claims"
          message="The API returned claims, but none match your current search or filters. Clear filters to see all entries."
        />
      )}

      {!loading && !error && filtered.length > 0 && (
        <PixelPanel title="Knowledge entries" testId="knowledge-dex-grid">
          <ul className="dex-claim-grid">
          {filtered.map((claim) => (
            <li key={claim.id}>
              <article className="dex-claim-card">
                <div className="dex-claim-badges">
                  <span className="dex-domain-badge">{claim.domain}</span>
                  <span className={`dex-confidence-badge ${confidenceClass(claim.confidence)}`}>
                    {claim.confidence}
                  </span>
                  <span className="dex-status-badge">{claimStatus(claim)}</span>
                </div>
                <p className="dex-claim-text">{claim.claim_text}</p>
                <time className="dex-claim-time" dateTime={claim.created_at}>
                  {claim.created_at}
                </time>
                {claim.sources.length > 0 ? (
                  <details className="dex-sources">
                    <summary>Sources ({claim.sources.length})</summary>
                    <ul>
                      {claim.sources.map((source) => (
                        <li key={source.id}>
                          <span className="dex-source-type">{source.source_type}</span>
                          <strong>{source.title}</strong>
                          {source.url ? (
                            <a href={source.url} target="_blank" rel="noreferrer">
                              {source.url}
                            </a>
                          ) : null}
                          {source.retrieved_at ? (
                            <span className="dex-source-time">retrieved {source.retrieved_at}</span>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  </details>
                ) : (
                  <p className="dex-no-sources">No linked sources.</p>
                )}
              </article>
            </li>
          ))}
          </ul>
        </PixelPanel>
      )}
    </section>
  );
}
