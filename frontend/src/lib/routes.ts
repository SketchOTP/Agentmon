export type DashboardRoute = {
  href: string;
  label: string;
};

export const DEDICATED_ROUTE_HREFS = new Set([
  "/provider-lab",
  "/battle-console",
  "/unknown-quests",
  "/moves",
  "/knowledge-dex",
  "/audit-ledger",
  "/agent-summary",
  "/brain-map",
  "/backup-restore",
  "/production-readiness",
  "/evolution-lab",
  "/avatar-studio",
  "/settings",
  "/permissions",
  "/golden-eval-suite",
  "/codebase-graph",
  "/onboarding",
]);

export const DASHBOARD_ROUTES: DashboardRoute[] = [
  { href: "/", label: "Home" },
  { href: "/battle-console", label: "Battle Console" },
  { href: "/agent-summary", label: "Agent Summary" },
  { href: "/moves", label: "Moves" },
  { href: "/knowledge-dex", label: "Knowledge Dex" },
  { href: "/unknown-quests", label: "Unknown Quests" },
  { href: "/brain-map", label: "Brain Map" },
  { href: "/codebase-graph", label: "Codebase Graph" },
  { href: "/evolution-lab", label: "Evolution Lab" },
  { href: "/avatar-studio", label: "Avatar Studio" },
  { href: "/provider-lab", label: "Provider Lab" },
  { href: "/audit-ledger", label: "Audit Ledger" },
  { href: "/settings", label: "Settings" },
  { href: "/backup-restore", label: "Backup/Restore" },
  { href: "/permissions", label: "Permissions" },
  { href: "/golden-eval-suite", label: "Golden Eval Suite" },
  { href: "/production-readiness", label: "Production Readiness" },
];

export function routeLabel(pathname: string): string {
  const match = DASHBOARD_ROUTES.find((route) => route.href === pathname);
  return match?.label ?? "Dashboard";
}
