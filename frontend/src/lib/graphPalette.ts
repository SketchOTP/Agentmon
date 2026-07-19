/** Pixel palette for d3/SVG graph rendering — matches --px-* in globals.css */
export const PIXEL_GRAPH = {
  ink: "#1a1c2c",
  accent: "#29366f",
  ok: "#3e8948",
  panel: "#f4e4c1",
} as const;

export const GRAPH_LABEL_COLORS: Record<string, string> = {
  Agent: PIXEL_GRAPH.accent,
  Task: PIXEL_GRAPH.ink,
  Skill: PIXEL_GRAPH.ok,
  AvatarGenome: PIXEL_GRAPH.accent,
  TaskAttempt: PIXEL_GRAPH.ink,
  Evaluation: PIXEL_GRAPH.ok,
  Unknown: PIXEL_GRAPH.panel,
  KnowledgeClaim: PIXEL_GRAPH.ok,
  ResearchResult: PIXEL_GRAPH.accent,
  XPEvent: PIXEL_GRAPH.ink,
  Cluster: PIXEL_GRAPH.accent,
  Source: PIXEL_GRAPH.panel,
};

export function graphLabelColor(label: string): string {
  return GRAPH_LABEL_COLORS[label] ?? PIXEL_GRAPH.accent;
}

/** Dark ink stroke so cream/panel fills stay visible on parchment backgrounds. */
export function graphNodeStroke(fill: string): string {
  return PIXEL_GRAPH.ink;
}

export function graphNodeStrokeWidth(fill: string): number {
  return fill === PIXEL_GRAPH.panel ? 2.5 : 1.5;
}
