"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type MutableRefObject } from "react";
import * as d3 from "d3";

import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import { PixelPanel } from "@/components/pixel";
import {
  type BrainMapEdge,
  type BrainMapNode,
  type BrainMapResponse,
  fetchBrainMap,
} from "@/lib/api";
import { graphLabelColor, graphNodeStroke, graphNodeStrokeWidth } from "@/lib/graphPalette";

import "./brain-map.css";

const SIM_TICKS = 120;
const CANVAS_WIDTH = 880;
const CANVAS_HEIGHT = 480;

const VIEW_OPTIONS = [
  { value: "task-neighborhood", label: "Task Neighborhood", active: true },
  { value: "skill-graph", label: "Skill Graph", active: true },
  { value: "unknown-graph", label: "Unknown Graph", active: false },
  { value: "knowledge-cluster", label: "Knowledge Cluster", active: false },
  { value: "evolution-trail", label: "Evolution Trail", active: false },
  { value: "provider-graph", label: "Provider Graph", active: false },
  { value: "stale-node", label: "Stale Node", active: false },
  { value: "duplicate-cluster", label: "Duplicate Cluster", active: false },
  { value: "conflict", label: "Conflict", active: false },
  { value: "avatar-lineage", label: "Avatar Lineage", active: false },
] as const;

type SimNode = BrainMapNode & {
  x?: number;
  y?: number;
  vx?: number;
  vy?: number;
  isCluster?: boolean;
  hiddenCount?: number;
};

type SimLink = d3.SimulationLinkDatum<SimNode> & {
  rel_type: string;
};

function buildVisibleGraph(
  data: BrainMapResponse,
  collapsedLabels: Set<string>,
  maxVisible: number,
): { nodes: SimNode[]; edges: BrainMapEdge[] } {
  const nodes: SimNode[] = [];
  const edges: BrainMapEdge[] = [];
  const byLabel = new Map<string, BrainMapNode[]>();

  for (const node of data.nodes) {
    if (node.label === "Agent") {
      nodes.push({ ...node });
      continue;
    }
    const bucket = byLabel.get(node.label) ?? [];
    bucket.push(node);
    byLabel.set(node.label, bucket);
  }

  for (const [label, group] of byLabel) {
    if (collapsedLabels.has(label)) {
      nodes.push({
        id: `cluster:${label}`,
        label: "Cluster",
        display_name: `${label} (${group.length})`,
        properties: { cluster_label: label, node_count: group.length },
        isCluster: true,
        hiddenCount: group.length,
      });
      continue;
    }
    nodes.push(...group.map((n) => ({ ...n })));
  }

  const nodeIds = new Set(nodes.map((n) => n.id));
  const clusterMap = new Map<string, string>();
  for (const [label] of byLabel) {
    if (collapsedLabels.has(label)) {
      clusterMap.set(label, `cluster:${label}`);
    }
  }

  for (const edge of data.edges) {
    let source = edge.source;
    let target = edge.target;
    const sourceNode = data.nodes.find((n) => n.id === source);
    const targetNode = data.nodes.find((n) => n.id === target);
    if (sourceNode && clusterMap.has(sourceNode.label)) {
      source = clusterMap.get(sourceNode.label)!;
    }
    if (targetNode && clusterMap.has(targetNode.label)) {
      target = clusterMap.get(targetNode.label)!;
    }
    if (!nodeIds.has(source) || !nodeIds.has(target) || source === target) {
      continue;
    }
    edges.push({ ...edge, source, target });
  }

  return { nodes: nodes.slice(0, maxVisible), edges };
}

function BrainMapGraph({
  data,
  collapsedLabels,
  maxVisible,
  selectedId,
  positionCache,
  onSelectNode,
  onToggleCluster,
}: {
  data: BrainMapResponse;
  collapsedLabels: Set<string>;
  maxVisible: number;
  selectedId: string | null;
  positionCache: MutableRefObject<Map<string, { x: number; y: number }>>;
  onSelectNode: (node: BrainMapNode) => void;
  onToggleCluster: (label: string) => void;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const visible = useMemo(
    () => buildVisibleGraph(data, collapsedLabels, maxVisible),
    [data, collapsedLabels, maxVisible],
  );

  useEffect(() => {
    const svgEl = svgRef.current;
    if (!svgEl || visible.nodes.length === 0) {
      return;
    }

    const nodes: SimNode[] = visible.nodes.map((node) => {
      const cached = positionCache.current.get(node.id);
      return {
        ...node,
        x: cached?.x ?? CANVAS_WIDTH / 2 + (Math.random() - 0.5) * 60,
        y: cached?.y ?? CANVAS_HEIGHT / 2 + (Math.random() - 0.5) * 60,
      };
    });

    const links: SimLink[] = visible.edges.map((edge) => ({
      source: edge.source,
      target: edge.target,
      rel_type: edge.rel_type,
    }));

    const simulation = d3
      .forceSimulation(nodes)
      .force(
        "link",
        d3
          .forceLink<SimNode, SimLink>(links)
          .id((d) => d.id)
          .distance(88)
          .strength(0.5),
      )
      .force("charge", d3.forceManyBody().strength(-150))
      .force("center", d3.forceCenter(CANVAS_WIDTH / 2, CANVAS_HEIGHT / 2))
      .force("collision", d3.forceCollide(22))
      .stop();

    for (let tick = 0; tick < SIM_TICKS; tick += 1) {
      simulation.tick();
    }
    simulation.stop();

    for (const node of nodes) {
      if (node.x != null && node.y != null) {
        positionCache.current.set(node.id, { x: node.x, y: node.y });
      }
    }

    const svg = d3.select(svgEl);
    svg.selectAll("*").remove();
    svg.attr("viewBox", `0 0 ${CANVAS_WIDTH} ${CANVAS_HEIGHT}`);

    const edgeGroup = svg.append("g").attr("class", "brain-map-edges");
    edgeGroup
      .selectAll("line")
      .data(links)
      .join("line")
      .attr("class", "brain-map-graph-edge")
      .attr("x1", (d) => (d.source as SimNode).x ?? 0)
      .attr("y1", (d) => (d.source as SimNode).y ?? 0)
      .attr("x2", (d) => (d.target as SimNode).x ?? 0)
      .attr("y2", (d) => (d.target as SimNode).y ?? 0);

    const nodeGroup = svg.append("g").attr("class", "brain-map-nodes");
    const nodeSel = nodeGroup
      .selectAll("g")
      .data(nodes)
      .join("g")
      .attr("class", (d) =>
        d.isCluster
          ? "brain-map-graph-node cluster"
          : d.id === selectedId
            ? "brain-map-graph-node selected"
            : "brain-map-graph-node",
      )
      .attr("transform", (d) => `translate(${d.x ?? 0},${d.y ?? 0})`);

    nodeSel
      .append("circle")
      .attr("r", (d) => (d.isCluster ? 20 : 14))
      .attr("fill", (d) => (d.isCluster ? graphLabelColor("Cluster") : graphLabelColor(d.label)))
      .attr("stroke", (d) => {
        const fill = d.isCluster ? graphLabelColor("Cluster") : graphLabelColor(d.label);
        return graphNodeStroke(fill);
      })
      .attr("stroke-width", (d) => {
        const fill = d.isCluster ? graphLabelColor("Cluster") : graphLabelColor(d.label);
        return graphNodeStrokeWidth(fill);
      });

    nodeSel
      .append("text")
      .attr("class", "brain-map-graph-label")
      .attr("y", 26)
      .attr("text-anchor", "middle")
      .text((d) => (d.isCluster ? d.display_name : d.label));

    nodeSel.on("click", (_event, d) => {
      if (d.isCluster) {
        const clusterLabel = String(d.properties.cluster_label ?? "");
        if (clusterLabel) {
          onToggleCluster(clusterLabel);
        }
        return;
      }
      onSelectNode(d);
    });
  }, [visible, selectedId, positionCache, onSelectNode, onToggleCluster]);

  const labels = useMemo(() => {
    const set = new Set(data.nodes.map((n) => n.label).filter((l) => l !== "Agent"));
    return Array.from(set).sort();
  }, [data.nodes]);

  return (
    <>
      <svg
        ref={svgRef}
        className="brain-map-svg"
        role="img"
        aria-label={`Brain map graph with ${visible.nodes.length} visible nodes`}
      />
      {labels.length > 0 && (
        <div className="brain-map-legend" aria-label="Collapsible clusters">
          {labels.map((label) => (
            <button
              key={label}
              type="button"
              className={collapsedLabels.has(label) ? "collapsed" : ""}
              onClick={() => onToggleCluster(label)}
            >
              {collapsedLabels.has(label) ? `Expand ${label}` : `Collapse ${label}`}
            </button>
          ))}
        </div>
      )}
    </>
  );
}

export default function BrainMapPage() {
  const [view, setView] = useState("task-neighborhood");
  const [maxNodes, setMaxNodes] = useState(50);
  const [status, setStatus] = useState("");
  const [domain, setDomain] = useState("");
  const [confidence, setConfidence] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [data, setData] = useState<BrainMapResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedNode, setSelectedNode] = useState<BrainMapNode | null>(null);
  const [collapsedLabels, setCollapsedLabels] = useState<Set<string>>(new Set());
  const positionCache = useRef(new Map<string, { x: number; y: number }>());

  const loadMap = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetchBrainMap({
        view,
        max_nodes: maxNodes,
        status: status || undefined,
        domain: domain || undefined,
        confidence: confidence || undefined,
        search_query: searchQuery || undefined,
      });
      setData(response);
      setSelectedNode(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load brain map");
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [view, maxNodes, status, domain, confidence, searchQuery]);

  useEffect(() => {
    void loadMap();
  }, [loadMap]);

  const toggleCluster = useCallback((label: string) => {
    setCollapsedLabels((prev) => {
      const next = new Set(prev);
      if (next.has(label)) {
        next.delete(label);
      } else {
        next.add(label);
      }
      return next;
    });
  }, []);

  const apiEmpty = !loading && !error && data !== null && data.nodes.length === 0;

  return (
    <section className="brain-map-page">
      <header>
        <h1>Brain Map</h1>
        <p className="brain-map-lead">
          Interactive KuzuDB graph explorer. Force layout runs once per data change — positions are
          cached for filter updates.
        </p>
      </header>

      <PixelPanel title="Graph filters" testId="brain-map-toolbar" className="brain-map-toolbar-wrap">
        <div className="brain-map-toolbar">
        <div className="brain-map-field">
          <label htmlFor="brain-view">View</label>
          <select
            id="brain-view"
            value={view}
            onChange={(e) => setView(e.target.value)}
          >
            {VIEW_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
                {!option.active ? " (stub)" : ""}
              </option>
            ))}
          </select>
        </div>
        <div className="brain-map-field">
          <label htmlFor="brain-max">Max nodes</label>
          <input
            id="brain-max"
            type="number"
            min={5}
            max={200}
            value={maxNodes}
            onChange={(e) => setMaxNodes(Number(e.target.value) || 50)}
          />
        </div>
        <div className="brain-map-field">
          <label htmlFor="brain-status">Status</label>
          <input
            id="brain-status"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            placeholder="e.g. done"
          />
        </div>
        <div className="brain-map-field">
          <label htmlFor="brain-domain">Domain</label>
          <input
            id="brain-domain"
            value={domain}
            onChange={(e) => setDomain(e.target.value)}
            placeholder="e.g. research"
          />
        </div>
        <div className="brain-map-field">
          <label htmlFor="brain-confidence">Confidence</label>
          <input
            id="brain-confidence"
            value={confidence}
            onChange={(e) => setConfidence(e.target.value)}
            placeholder="e.g. high"
          />
        </div>
        <div className="brain-map-field">
          <label htmlFor="brain-search">Search</label>
          <input
            id="brain-search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Filter nodes…"
          />
        </div>
      </div>
      </PixelPanel>

      {loading && <LoadingState message="Loading brain map…" />}
      {!loading && error && <ErrorState message={error} onRetry={() => void loadMap()} />}
      {apiEmpty && (
        <EmptyState
          title="Brain map is empty"
          message="No nodes matched this view and filter set. Complete tasks, add skills, or switch views."
        />
      )}

      {!loading && !error && data && data.nodes.length > 0 && (
        <div className="brain-map-layout">
          <PixelPanel title="Mind graph" testId="brain-map-canvas" className="brain-map-canvas-panel">
            <BrainMapGraph
              data={data}
              collapsedLabels={collapsedLabels}
              maxVisible={maxNodes}
              selectedId={selectedNode?.id ?? null}
              positionCache={positionCache}
              onSelectNode={setSelectedNode}
              onToggleCluster={toggleCluster}
            />
          </PixelPanel>
          <PixelPanel title="Node details" testId="brain-map-drawer" className="brain-map-drawer">
            {!selectedNode && (
              <EmptyState
                title="No node selected"
                message="Click a node in the graph to inspect its properties."
              />
            )}
            {selectedNode && (
              <dl className="brain-map-prop-grid">
                <div>
                  <dt>ID</dt>
                  <dd>{selectedNode.id}</dd>
                </div>
                <div>
                  <dt>Label</dt>
                  <dd>{selectedNode.label}</dd>
                </div>
                <div>
                  <dt>Display</dt>
                  <dd>{selectedNode.display_name}</dd>
                </div>
                {Object.entries(selectedNode.properties).map(([key, value]) => (
                  <div key={key}>
                    <dt>{key}</dt>
                    <dd>{String(value)}</dd>
                  </div>
                ))}
              </dl>
            )}
          </PixelPanel>
        </div>
      )}
    </section>
  );
}
