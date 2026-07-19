"use client";

import EmptyState from "@/components/EmptyState";

export default function CodebaseGraphPage() {
  return (
    <section className="page-stack" data-testid="codebase-graph-page">
      <h1>Codebase Graph</h1>
      <p className="muted">
        The full Codebase Indexer graph is not release-active in this dashboard build. This page
        does not show synthetic progress or a fake graph — only governed boundaries and related
        knowledge surfaces.
      </p>

      <EmptyState
        title="Indexer not release-active"
        message="A live codebase graph requires the release-active Codebase Indexer pipeline. Until that gate clears, use Brain Map and Knowledge Dex for governed knowledge navigation."
      />

      <article className="summary-panel" data-testid="codebase-graph-degraded">
        <h2>Related knowledge surfaces</h2>
        <ul className="action-row">
          <li>
            <a href="/brain-map">Brain Map</a> — Kuzu neighborhood and brain structure
          </li>
          <li>
            <a href="/knowledge-dex">Knowledge Dex</a> — sourced claims and research evidence
          </li>
        </ul>
        <p className="muted" data-testid="codebase-graph-status">
          Status: degraded / not available — no indexer materialization is shown here.
        </p>
      </article>
    </section>
  );
}
