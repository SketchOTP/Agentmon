"use client";

import EmptyState from "@/components/EmptyState";
import { PixelPanel } from "@/components/pixel";

import "../operator-pages.css";

export default function CodebaseGraphPage() {
  return (
    <section className="page-stack operator-page" data-testid="codebase-graph-page">
      <h1>Codebase Graph</h1>
      <p className="muted page-lead">
        The full Codebase Indexer graph is not release-active in this dashboard build. This page
        does not show synthetic progress or a fake graph — only governed boundaries and related
        knowledge surfaces.
      </p>

      <PixelPanel title="Indexer status" testId="codebase-graph-empty-panel">
        <EmptyState
          title="Indexer not release-active"
          message="A live codebase graph requires the release-active Codebase Indexer pipeline. Until that gate clears, use Brain Map and Knowledge Dex for governed knowledge navigation."
        />
      </PixelPanel>

      <PixelPanel title="Related knowledge surfaces" testId="codebase-graph-degraded">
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
      </PixelPanel>
    </section>
  );
}
