import { DASHBOARD_ROUTES, type DashboardRoute } from "@/lib/routes";

export type HubDoor = {
  href: string;
  label: string;
  x: number;
  y: number;
};

/** Curated doors drawn on the canvas; every non-home route must still appear in hubMenuRoutes(). */
export const HUB_PRIMARY_DOORS: HubDoor[] = [
  { href: "/battle-console", label: "Battle Arena", x: 48, y: 40 },
  { href: "/moves", label: "Move Dojo", x: 140, y: 40 },
  { href: "/knowledge-dex", label: "Knowledge Dex", x: 232, y: 40 },
  { href: "/brain-map", label: "Brain Lab", x: 48, y: 100 },
  { href: "/agent-summary", label: "Trainer Card", x: 140, y: 100 },
  { href: "/evolution-lab", label: "Evolution Lab", x: 232, y: 100 },
  { href: "/provider-lab", label: "Provider Lab", x: 48, y: 136 },
  { href: "/backup-restore", label: "PC Box", x: 140, y: 136 },
];

export function hubMenuRoutes(): DashboardRoute[] {
  return DASHBOARD_ROUTES.filter((route) => route.href !== "/");
}
