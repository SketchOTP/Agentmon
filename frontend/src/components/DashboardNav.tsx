"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { DASHBOARD_ROUTES } from "@/lib/routes";

export default function DashboardNav() {
  const pathname = usePathname();

  return (
    <nav className="dashboard-nav game-menu" aria-label="Dashboard">
      <ul>
        {DASHBOARD_ROUTES.map((route) => {
          const active = pathname === route.href;
          return (
            <li key={route.href}>
              <Link
                href={route.href}
                className={
                  active ? "nav-link game-menu-item active" : "nav-link game-menu-item"
                }
                aria-current={active ? "page" : undefined}
              >
                {route.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
