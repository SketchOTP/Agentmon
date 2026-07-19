# Pixel World Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild all 17 AgentMon dashboard routes as a GBA/Switch-inspired pixel game UI with a canvas hub, canvas Battle Console, shared pixel primitives, and diegetic empty states — without breaking existing Playwright `data-testid` contracts.

**Architecture:** CSS design tokens + bundled pixel fonts + shared React primitives dress every page. Home becomes a canvas “town” hub with a parallel DOM menu. Battle Console becomes a canvas battle scene with DOM overlays for testids/actions. Existing panel fetch/logic stays; only chrome and empty-state UX change. Suspected data bugs are logged to a findings file, not fixed inline.

**Tech Stack:** Next.js (frontend), React client components, hand-rolled Canvas 2D (no game engine), existing `d3` for graphs, Playwright for tests, local OFL pixel fonts under `frontend/public/fonts/`.

**Spec:** `docs/superpowers/specs/2026-07-19-pixel-world-dashboard-design.md`

## Global Constraints

- No game-engine npm dependency (no Phaser, Pixi, Godot, etc.).
- Fonts must be bundled locally under `frontend/public/fonts/` (no CDN).
- Preserve all existing Playwright `data-testid` attributes; add new ones only when listed in this plan.
- No backend API changes; no drive-by data-bug fixes — append to `docs/superpowers/findings/2026-07-19-pixel-world-empty-panels.md`.
- App must remain usable after each task (progressive reskin).
- Read `frontend/AGENTS.md` / Next.js local docs before unfamiliar App Router edits.
- Do not kill the release soak process if it is running.
- Commit only when the human asks (plan steps show suggested commit messages; skip `git commit` unless requested).

## File map

| Path | Responsibility |
| --- | --- |
| `frontend/public/fonts/*` | Vendored OFL pixel fonts + `LICENSE.txt` |
| `frontend/src/app/globals.css` | Pixel tokens, `@font-face`, shell, panel/button/table chrome |
| `frontend/src/components/pixel/PixelPanel.tsx` | 9-slice-style bordered window |
| `frontend/src/components/pixel/PixelButton.tsx` | Chunky menu button |
| `frontend/src/components/pixel/StatBar.tsx` | HP-style bar |
| `frontend/src/components/pixel/TypeBadge.tsx` | Small colored chip |
| `frontend/src/components/pixel/DialogBox.tsx` | Bottom dialog + ▼ |
| `frontend/src/components/pixel/PixelEmptyState.tsx` | Diegetic empty UI |
| `frontend/src/components/pixel/index.ts` | Barrel exports |
| `frontend/src/components/EmptyState.tsx` | Delegate to `PixelEmptyState` (keep props) |
| `frontend/src/components/LoadingState.tsx` | Pixel loading copy |
| `frontend/src/components/ErrorState.tsx` | Pixel error framing |
| `frontend/src/components/ThemeToggle.tsx` | `pixel` / `pixel-lab` themes |
| `frontend/src/components/DashboardNav.tsx` | Compact game-menu list |
| `frontend/src/app/layout.tsx` | Pixel shell; default `data-theme="pixel"` |
| `frontend/src/lib/hubRoutes.ts` | Primary hub doors + full route list helper |
| `frontend/src/components/hub/HubScene.tsx` | Canvas hub renderer + keyboard |
| `frontend/src/components/hub/TrainerCard.tsx` | Overlay card (level/XP/stage) |
| `frontend/src/app/page.tsx` | Hub page (preserve home testids) |
| `frontend/src/lib/battleScene.ts` | Pure battle scene draw helpers (testable) |
| `frontend/src/components/battle/BattleScene.tsx` | Canvas battle presentation |
| `frontend/src/app/battle-console/page.tsx` | Integrate scene; keep API + testids |
| `frontend/src/app/battle-console/battle.css` | Battle pixel layout |
| Per-route `page.tsx` + `*.css` | Pixel classnames / empty states |
| `frontend/tests/hub.spec.ts` | Hub smoke |
| `frontend/tests/battle-scene.spec.ts` | Battle menu/dialog smoke |
| `docs/superpowers/findings/2026-07-19-pixel-world-empty-panels.md` | Empty/data findings log |

---

### Task 1: Vendor fonts + pixel CSS tokens

**Files:**
- Create: `frontend/public/fonts/LICENSE.txt`
- Create: `frontend/public/fonts/PressStart2P-Regular.ttf` (OFL; download from Google Fonts “Press Start 2P” release zip)
- Create: `frontend/public/fonts/PixelOperator-Bold.ttf` OR document fallback: if a second body font is unavailable, use Press Start 2P at smaller sizes for headings only and `ui-monospace` pixel-scaled body — prefer adding free OFL body font `Pixelify Sans` TTF as `PixelifySans-Regular.ttf` if Press Start proves too chunky for tables
- Modify: `frontend/src/app/globals.css`
- Modify: `frontend/src/components/ThemeToggle.tsx`
- Modify: `frontend/src/app/layout.tsx` (theme attribute only in this task)

**Interfaces:**
- Consumes: none
- Produces: CSS vars `--px-bg`, `--px-panel`, `--px-ink`, `--px-muted`, `--px-accent`, `--px-accent-2`, `--px-danger`, `--px-ok`, `--px-border`, `--px-shadow`, `--font-pixel-display`, `--font-pixel-body`; themes `pixel` and `pixel-lab`

- [ ] **Step 1: Download fonts into `frontend/public/fonts/`**

```bash
cd /home/sketch/Projects/Agentmon/frontend/public/fonts
# Place PressStart2P-Regular.ttf and PixelifySans-Regular.ttf (OFL)
# Write LICENSE.txt naming both fonts and OFL
ls -la
```

Expected: both `.ttf` files + `LICENSE.txt` present.

- [ ] **Step 2: Replace theme tokens in `globals.css`**

Replace the `:root` / `[data-theme="monster"]` / `[data-theme="operator"]` blocks with:

```css
@font-face {
  font-family: "Press Start 2P";
  src: url("/fonts/PressStart2P-Regular.ttf") format("truetype");
  font-weight: 400;
  font-style: normal;
  font-display: swap;
}

@font-face {
  font-family: "Pixelify Sans";
  src: url("/fonts/PixelifySans-Regular.ttf") format("truetype");
  font-weight: 400;
  font-style: normal;
  font-display: swap;
}

:root,
[data-theme="pixel"] {
  --px-bg: #c4d6a8;
  --px-panel: #f4e4c1;
  --px-ink: #1a1c2c;
  --px-muted: #3e3546;
  --px-accent: #e83b3b;
  --px-accent-2: #3e8948;
  --px-danger: #b13e53;
  --px-ok: #3e8948;
  --px-border: #1a1c2c;
  --px-shadow: #262b44;
  --px-link: #29366f;
  --font-pixel-display: "Press Start 2P", monospace;
  --font-pixel-body: "Pixelify Sans", "Press Start 2P", monospace;
  --bg: var(--px-bg);
  --panel: var(--px-panel);
  --text: var(--px-ink);
  --muted: var(--px-muted);
  --accent: var(--px-accent);
  --accent-strong: var(--px-accent-2);
  --border: var(--px-border);
  --shadow: 4px 4px 0 var(--px-shadow);
}

[data-theme="pixel-lab"] {
  --px-bg: #e8e4d4;
  --px-panel: #fff8e7;
  --px-ink: #1a1c2c;
  --px-muted: #5a5340;
  --px-accent: #29366f;
  --px-accent-2: #3e8948;
  --px-danger: #b13e53;
  --px-ok: #3e8948;
  --px-border: #1a1c2c;
  --px-shadow: #3e3546;
  --px-link: #29366f;
  --font-pixel-display: "Press Start 2P", monospace;
  --font-pixel-body: "Pixelify Sans", "Press Start 2P", monospace;
  --bg: var(--px-bg);
  --panel: var(--px-panel);
  --text: var(--px-ink);
  --muted: var(--px-muted);
  --accent: var(--px-accent);
  --accent-strong: var(--px-accent-2);
  --border: var(--px-border);
  --shadow: 4px 4px 0 var(--px-shadow);
}

html,
body {
  margin: 0;
  min-height: 100%;
  font-family: var(--font-pixel-body);
  background: var(--bg);
  color: var(--text);
  image-rendering: pixelated;
}

h1,
h2,
h3,
.brand-title,
.nav-link {
  font-family: var(--font-pixel-display);
  letter-spacing: 0;
  line-height: 1.6;
}

/* Remove soft radius / blur from shell */
.app-header,
.app-sidebar,
.summary-panel,
.page-state {
  border: 4px solid var(--px-border);
  border-radius: 0;
  box-shadow: var(--shadow);
  backdrop-filter: none;
  background: var(--panel);
}

.brand-mark {
  border-radius: 0;
  border: 3px solid var(--px-border);
  background: var(--px-accent);
  box-shadow: var(--shadow);
}
```

Keep remaining layout rules; delete `backdrop-filter` and large border-radius utilities as you encounter them in this file.

- [ ] **Step 3: Point layout + ThemeToggle at new themes**

In `layout.tsx`:

```tsx
<html lang="en" data-theme="pixel" suppressHydrationWarning>
```

In `ThemeToggle.tsx`:

```tsx
type Theme = "pixel" | "pixel-lab";

const STORAGE_KEY = "agentmon-theme";

function applyTheme(theme: Theme) {
  document.documentElement.setAttribute("data-theme", theme);
}

export default function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>("pixel");

  useEffect(() => {
    const stored = localStorage.getItem(STORAGE_KEY);
    const initial: Theme = stored === "pixel-lab" ? "pixel-lab" : "pixel";
    setTheme(initial);
    applyTheme(initial);
  }, []);

  function toggleTheme() {
    const next: Theme = theme === "pixel" ? "pixel-lab" : "pixel";
    setTheme(next);
    applyTheme(next);
    localStorage.setItem(STORAGE_KEY, next);
  }

  return (
    <button type="button" className="theme-toggle" onClick={toggleTheme}>
      Theme: {theme === "pixel" ? "Field" : "Lab"}
    </button>
  );
}
```

- [ ] **Step 4: Visual smoke**

```bash
# with frontend already on :3018
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3018/
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3018/fonts/PressStart2P-Regular.ttf
```

Expected: `200` / `200`. Manually confirm parchment palette in browser.

- [ ] **Step 5: Suggested commit** (only if user requests)

```bash
git add frontend/public/fonts frontend/src/app/globals.css frontend/src/app/layout.tsx frontend/src/components/ThemeToggle.tsx
git commit -m "feat(ui): vendor pixel fonts and Field/Lab theme tokens"
```

---

### Task 2: Pixel primitives

**Files:**
- Create: `frontend/src/components/pixel/PixelPanel.tsx`
- Create: `frontend/src/components/pixel/PixelButton.tsx`
- Create: `frontend/src/components/pixel/StatBar.tsx`
- Create: `frontend/src/components/pixel/TypeBadge.tsx`
- Create: `frontend/src/components/pixel/DialogBox.tsx`
- Create: `frontend/src/components/pixel/PixelEmptyState.tsx`
- Create: `frontend/src/components/pixel/index.ts`
- Create: `frontend/src/components/pixel/pixel.css`
- Modify: `frontend/src/app/layout.tsx` (import `pixel.css`)
- Modify: `frontend/src/components/EmptyState.tsx`
- Modify: `frontend/src/components/LoadingState.tsx`
- Modify: `frontend/src/components/ErrorState.tsx`
- Create: `frontend/tests/pixel-primitives.spec.ts`

**Interfaces:**
- Consumes: CSS vars from Task 1
- Produces:
  - `PixelPanel({ title?: string, children, className?, testId?: string })`
  - `PixelButton({ children, onClick?, href?, disabled?, testId?, variant?: "primary"|"danger"|"ghost" })`
  - `StatBar({ label: string, value: number, max: number, testId?: string })`
  - `TypeBadge({ label: string, tone?: "neutral"|"ok"|"danger"|"accent" })`
  - `DialogBox({ lines: string[], testId?: string })`
  - `PixelEmptyState({ title?: string, message: string, testId?: string })`

- [ ] **Step 1: Write failing Playwright smoke for EmptyState styling hook**

```ts
// frontend/tests/pixel-primitives.spec.ts
import { expect, test } from "@playwright/test";

test("home empty path still exposes page-state-empty class via EmptyState", async ({ page }) => {
  await page.route("**/api/agent/summary", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ agent: null }),
    });
  });
  await page.goto("/");
  await expect(page.locator(".page-state-empty")).toBeVisible();
  await expect(page.locator(".pixel-empty")).toBeVisible();
});
```

- [ ] **Step 2: Run test — expect FAIL (`.pixel-empty` missing)**

```bash
cd /home/sketch/Projects/Agentmon/frontend
npx playwright test tests/pixel-primitives.spec.ts --reporter=line
```

Expected: FAIL mentioning `.pixel-empty`.

- [ ] **Step 3: Implement primitives + wire EmptyState**

`PixelEmptyState.tsx`:

```tsx
type Props = { title?: string; message: string; testId?: string };

export default function PixelEmptyState({
  title = "Nothing here yet",
  message,
  testId,
}: Props) {
  return (
    <div
      className="page-state page-state-empty pixel-empty"
      role="status"
      data-testid={testId}
    >
      <strong className="page-state-title">{title}</strong>
      <p className="page-state-message">{message}</p>
    </div>
  );
}
```

`EmptyState.tsx`:

```tsx
import PixelEmptyState from "@/components/pixel/PixelEmptyState";

type EmptyStateProps = {
  title?: string;
  message: string;
};

export default function EmptyState(props: EmptyStateProps) {
  return <PixelEmptyState {...props} />;
}
```

`StatBar.tsx`:

```tsx
type Props = { label: string; value: number; max: number; testId?: string };

export default function StatBar({ label, value, max, testId }: Props) {
  const pct = max <= 0 ? 0 : Math.max(0, Math.min(100, (value / max) * 100));
  return (
    <div className="stat-bar" data-testid={testId}>
      <div className="stat-bar-label">
        <span>{label}</span>
        <span>
          {value}/{max}
        </span>
      </div>
      <div className="stat-bar-track" aria-hidden="true">
        <div className="stat-bar-fill" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
```

`PixelPanel.tsx`:

```tsx
import type { ReactNode } from "react";

type Props = {
  title?: string;
  children: ReactNode;
  className?: string;
  testId?: string;
};

export default function PixelPanel({ title, children, className, testId }: Props) {
  return (
    <article
      className={["pixel-panel", "summary-panel", className].filter(Boolean).join(" ")}
      data-testid={testId}
    >
      {title ? <h2 className="pixel-panel-title">{title}</h2> : null}
      {children}
    </article>
  );
}
```

`PixelButton.tsx`:

```tsx
import Link from "next/link";
import type { ReactNode } from "react";

type Props = {
  children: ReactNode;
  onClick?: () => void;
  href?: string;
  disabled?: boolean;
  testId?: string;
  variant?: "primary" | "danger" | "ghost";
};

export default function PixelButton({
  children,
  onClick,
  href,
  disabled,
  testId,
  variant = "primary",
}: Props) {
  const className = `pixel-btn pixel-btn-${variant}`;
  if (href && !disabled) {
    return (
      <Link href={href} className={className} data-testid={testId}>
        {children}
      </Link>
    );
  }
  return (
    <button
      type="button"
      className={className}
      onClick={onClick}
      disabled={disabled}
      data-testid={testId}
    >
      {children}
    </button>
  );
}
```

`TypeBadge.tsx`:

```tsx
type Props = { label: string; tone?: "neutral" | "ok" | "danger" | "accent" };

export default function TypeBadge({ label, tone = "neutral" }: Props) {
  return <span className={`type-badge type-badge-${tone}`}>{label}</span>;
}
```

`DialogBox.tsx`:

```tsx
type Props = { lines: string[]; testId?: string };

export default function DialogBox({ lines, testId }: Props) {
  return (
    <div className="dialog-box" data-testid={testId ?? "dialog-box"}>
      {lines.map((line, i) => (
        <p key={`${i}-${line.slice(0, 12)}`}>{line}</p>
      ))}
      <span className="dialog-advance" aria-hidden="true">
        ▼
      </span>
    </div>
  );
}
```

`index.ts`:

```ts
export { default as PixelPanel } from "./PixelPanel";
export { default as PixelButton } from "./PixelButton";
export { default as StatBar } from "./StatBar";
export { default as TypeBadge } from "./TypeBadge";
export { default as DialogBox } from "./DialogBox";
export { default as PixelEmptyState } from "./PixelEmptyState";
```

Add `pixel.css` with `.pixel-btn`, `.stat-bar-*`, `.type-badge-*`, `.dialog-box`, hard borders, no radius. Import it from `layout.tsx`.

Update `LoadingState` / `ErrorState` wrappers to add classes `pixel-loading` / `pixel-error` without changing prop APIs.

- [ ] **Step 4: Re-run Playwright**

```bash
cd /home/sketch/Projects/Agentmon/frontend
npx playwright test tests/pixel-primitives.spec.ts --reporter=line
```

Expected: PASS.

- [ ] **Step 5: Suggested commit** (only if user requests)

```bash
git add frontend/src/components/pixel frontend/src/components/EmptyState.tsx frontend/src/components/LoadingState.tsx frontend/src/components/ErrorState.tsx frontend/src/app/layout.tsx frontend/tests/pixel-primitives.spec.ts
git commit -m "feat(ui): add pixel primitives and diegetic empty state"
```

---

### Task 3: Game-menu nav shell + findings log scaffold

**Files:**
- Modify: `frontend/src/components/DashboardNav.tsx`
- Modify: `frontend/src/app/layout.tsx`
- Modify: `frontend/src/app/globals.css` (sidebar as compact menu)
- Create: `docs/superpowers/findings/2026-07-19-pixel-world-empty-panels.md`

**Interfaces:**
- Consumes: `DASHBOARD_ROUTES` from `frontend/src/lib/routes.ts`
- Produces: nav still lists every route; visual style is game-menu; findings file header ready

- [ ] **Step 1: Scaffold findings file**

```md
# Pixel World — empty / sparse panel findings

Append-only. Do not fix backend here.

| Date | Route | Panel / testid | Request | Observed | Suspected cause |
| --- | --- | --- | --- | --- | --- |
```

- [ ] **Step 2: Restyle `DashboardNav` as compact game menu**

Keep the same `Link` map over `DASHBOARD_ROUTES`. Add class `game-menu` on `<nav>` and `game-menu-item` on links. No route removals.

```tsx
<nav className="dashboard-nav game-menu" aria-label="Dashboard">
```

- [ ] **Step 3: Soften layout brand copy toward game chrome**

In `layout.tsx` brand block:

```tsx
<p className="brand-eyebrow">AgentMon</p>
<h1 className="brand-title">World Map</h1>
```

(Page titles inside routes still own their H1s.)

- [ ] **Step 4: Smoke existing nav-dependent tests (sample)**

```bash
cd /home/sketch/Projects/Agentmon/frontend
npx playwright test tests/moves.spec.ts -g "loads" --reporter=line
```

Expected: PASS (or same baseline as before this task — do not regress).

- [ ] **Step 5: Suggested commit** (only if user requests)

```bash
git add frontend/src/components/DashboardNav.tsx frontend/src/app/layout.tsx frontend/src/app/globals.css docs/superpowers/findings/2026-07-19-pixel-world-empty-panels.md
git commit -m "feat(ui): game-menu nav shell and empty-panel findings log"
```

---

### Task 4: Hub route helpers + TrainerCard

**Files:**
- Create: `frontend/src/lib/hubRoutes.ts`
- Create: `frontend/src/components/hub/TrainerCard.tsx`
- Create: `frontend/tests/hub-routes.test.ts` — if no vitest/jest, use a tiny Node assert script instead: `frontend/scripts/check_hub_routes.mjs`

**Interfaces:**
- Consumes: `DASHBOARD_ROUTES` from `routes.ts`
- Produces:
  - `HUB_PRIMARY_DOORS: { href: string; label: string; x: number; y: number }[]`
  - `hubMenuRoutes(): DashboardRoute[]` — all routes except `/`
  - `TrainerCard` props: `{ name: string; level: number; totalXp: number; stage: string; xpToNext?: number }`

- [ ] **Step 1: Write failing Node check**

```js
// frontend/scripts/check_hub_routes.mjs
import assert from "node:assert/strict";
import { HUB_PRIMARY_DOORS, hubMenuRoutes } from "../src/lib/hubRoutes.ts";
```

If TS import from `.mjs` is painful, duplicate the invariant in a pure `.mjs` module that re-exports constants, **or** put constants in `frontend/src/lib/hubRoutes.ts` and test with:

```bash
cd /home/sketch/Projects/Agentmon/frontend
node --experimental-strip-types --test scripts/check_hub_routes.mts
```

Prefer implementing `hubRoutes.ts` first with the check as:

```js
// frontend/scripts/check_hub_routes.mjs
import assert from "node:assert/strict";
import { createRequire } from "node:module";

// Keep invariants duplicated as data for the script OR compile via tsx if available.
// Canonical implementation lives in src/lib/hubRoutes.ts — script imports via dynamic path after build.
// Simplest path for this repo: assert by reading the TS file text for required hrefs.
import fs from "node:fs";
const src = fs.readFileSync(new URL("../src/lib/hubRoutes.ts", import.meta.url), "utf8");
for (const href of ["/battle-console", "/moves", "/provider-lab", "/backup-restore"]) {
  assert.match(src, new RegExp(href.replace("/", "\\/")));
}
console.log("hub routes check ok");
```

- [ ] **Step 2: Run check — FAIL until file exists**

```bash
cd /home/sketch/Projects/Agentmon/frontend
node scripts/check_hub_routes.mjs
```

Expected: FAIL (ENOENT).

- [ ] **Step 3: Implement `hubRoutes.ts` + `TrainerCard`**

```ts
// frontend/src/lib/hubRoutes.ts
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
  { href: "/provider-lab", label: "Provider Lab", x: 48, y: 160 },
  { href: "/backup-restore", label: "PC Box", x: 140, y: 160 },
];

export function hubMenuRoutes(): DashboardRoute[] {
  return DASHBOARD_ROUTES.filter((r) => r.href !== "/");
}
```

`TrainerCard.tsx` uses `PixelPanel` + `StatBar`; expose existing home testids on the values:

```tsx
<dd data-testid="home-agent-level">{level}</dd>
<dd data-testid="home-agent-stage">{stage}</dd>
<dd data-testid="home-agent-xp">{totalXp}</dd>
```

- [ ] **Step 4: Re-run check — PASS**

```bash
node scripts/check_hub_routes.mjs
```

Expected: `hub routes check ok`.

- [ ] **Step 5: Suggested commit** (only if user requests)

```bash
git add frontend/src/lib/hubRoutes.ts frontend/src/components/hub/TrainerCard.tsx frontend/scripts/check_hub_routes.mjs
git commit -m "feat(ui): hub route helpers and trainer card"
```

---

### Task 5: Hub canvas scene + replace Home page

**Files:**
- Create: `frontend/src/components/hub/HubScene.tsx`
- Modify: `frontend/src/app/page.tsx`
- Create: `frontend/tests/hub.spec.ts`

**Interfaces:**
- Consumes: `HUB_PRIMARY_DOORS`, `hubMenuRoutes`, `TrainerCard`, existing home fetch helpers from `@/lib/api`
- Produces: Home remains `data-testid="home-page"`; doors/menu navigate; keyboard arrows+Enter work; keep `home-link-battle-console`, `home-agent-*`, `home-recent-battles`

- [ ] **Step 1: Write failing hub Playwright smoke**

```ts
// frontend/tests/hub.spec.ts
import { expect, test } from "@playwright/test";

const mockSummary = {
  agent: {
    id: "a1",
    name: "SmokeMon",
    species_name: "Quadruped",
    level: 7,
    total_xp: 100,
    current_level_xp: 10,
    xp_to_next_level: 90,
    evolution_stage: "Trained",
    created_at: "2026-01-01T00:00:00Z",
  },
  birth_certificate: null,
  skills: [],
  recent_tasks: [],
};

test("hub menu can open battle console", async ({ page }) => {
  await page.route("**/api/agent/summary", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(mockSummary) }),
  );
  await page.route("**/api/**", (route) => {
    if (route.request().url().includes("/api/agent/summary")) return route.fallback();
    return route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
  });
  await page.goto("/");
  await expect(page.getByTestId("home-page")).toBeVisible();
  await expect(page.getByTestId("hub-canvas")).toBeVisible();
  await expect(page.getByTestId("hub-game-menu")).toBeVisible();
  await page.getByTestId("hub-menu-battle-console").click();
  await expect(page).toHaveURL(/\/battle-console/);
});
```

- [ ] **Step 2: Run — FAIL**

```bash
cd /home/sketch/Projects/Agentmon/frontend
npx playwright test tests/hub.spec.ts --reporter=line
```

Expected: FAIL (`hub-canvas` missing).

- [ ] **Step 3: Implement `HubScene` + rewrite `page.tsx`**

`HubScene.tsx` requirements:
- `<canvas data-testid="hub-canvas" width={320} height={180} />` scaled via CSS
- Draw tiled floor + door rects from `HUB_PRIMARY_DOORS`
- Draw avatar as pixelated image if URL available (`/api/...` avatar endpoint if already used on home; else colored square placeholder)
- Click hit-testing on doors → `router.push(href)`
- Arrow keys move a selection index; Enter navigates
- Do not remove keyboard focus from the parallel menu

`page.tsx` structure:
- Outer `<section data-testid="home-page">`
- `HubScene`
- Compact `<nav data-testid="hub-game-menu">` mapping `hubMenuRoutes()` with `data-testid={`hub-menu-${slug}`}` where slug is href without leading slash and with `/` → `-` (e.g. `battle-console`)
- Keep `data-testid="home-link-battle-console"` on the Battle Console menu link (duplicate testid allowed on same element as `hub-menu-battle-console` via single element having one testid — prefer keeping `home-link-battle-console` on that link and also accept hub-menu-* for new tests; **update hub.spec to use `home-link-battle-console` if only one testid allowed**)

Canonical: Battle Console link keeps `data-testid="home-link-battle-console"`. Hub spec should click that. Additional links use `hub-menu-<slug>`.

- TrainerCard with level/xp/stage testids
- Preserve recent battles list + governance warnings panels (can wrap in `PixelPanel`)

- [ ] **Step 4: Re-run hub.spec — PASS**

```bash
npx playwright test tests/hub.spec.ts --reporter=line
```

Expected: PASS.

- [ ] **Step 5: Suggested commit** (only if user requests)

```bash
git add frontend/src/components/hub frontend/src/app/page.tsx frontend/tests/hub.spec.ts
git commit -m "feat(ui): canvas world-map hub replacing Home"
```

---

### Task 6: Battle scene pure helpers + canvas integration

**Files:**
- Create: `frontend/src/lib/battleScene.ts`
- Create: `frontend/scripts/check_battle_scene.mjs`
- Create: `frontend/src/components/battle/BattleScene.tsx`
- Modify: `frontend/src/app/battle-console/page.tsx`
- Modify: `frontend/src/app/battle-console/battle.css`
- Create: `frontend/tests/battle-scene.spec.ts`

**Interfaces:**
- Consumes: existing battle console state (prompt, tasks, moves, dialog strings already in page)
- Produces:
  - `drawBattleScene(ctx, state: BattleSceneState): void`
  - `BattleSceneState = { agentName: string; foeLabel: string; foeHp: number; foeHpMax: number; agentHp: number; agentHpMax: number; dialogLines: string[] }`
  - DOM overlays keep `data-testid="battle-move-panel"` and per-move `battle-move-${id}`

- [ ] **Step 1: Write pure helper check**

```js
// frontend/scripts/check_battle_scene.mjs
import fs from "node:fs";
import assert from "node:assert/strict";
const src = fs.readFileSync(new URL("../src/lib/battleScene.ts", import.meta.url), "utf8");
assert.match(src, /export function drawBattleScene/);
assert.match(src, /BattleSceneState/);
console.log("battle scene check ok");
```

- [ ] **Step 2: Implement `battleScene.ts`**

```ts
export type BattleSceneState = {
  agentName: string;
  foeLabel: string;
  foeHp: number;
  foeHpMax: number;
  agentHp: number;
  agentHpMax: number;
  dialogLines: string[];
};

export function hpRatio(value: number, max: number): number {
  if (max <= 0) return 0;
  return Math.max(0, Math.min(1, value / max));
}

export function drawBattleScene(
  ctx: CanvasRenderingContext2D,
  state: BattleSceneState,
  width = 320,
  height = 180,
): void {
  ctx.imageSmoothingEnabled = false;
  ctx.fillStyle = "#88c070";
  ctx.fillRect(0, 0, width, height);
  // foe platform
  ctx.fillStyle = "#3e8948";
  ctx.fillRect(180, 36, 100, 12);
  ctx.fillStyle = "#1a1c2c";
  ctx.fillRect(200, 16, 48, 32);
  // agent platform
  ctx.fillStyle = "#3e8948";
  ctx.fillRect(40, 110, 100, 12);
  ctx.fillStyle = "#b13e53";
  ctx.fillRect(56, 78, 48, 32);
  // HP bars
  const foeW = Math.floor(80 * hpRatio(state.foeHp, state.foeHpMax));
  ctx.fillStyle = "#1a1c2c";
  ctx.fillRect(170, 8, 84, 8);
  ctx.fillStyle = "#e83b3b";
  ctx.fillRect(172, 10, foeW, 4);
}
```

- [ ] **Step 3: Write Playwright battle-scene smoke**

```ts
// frontend/tests/battle-scene.spec.ts
import { expect, test } from "@playwright/test";

test("battle console shows canvas scene and move panel testid", async ({ page }) => {
  await page.route("**/api/**", async (route) => {
    const url = route.request().url();
    if (url.includes("/api/agent/summary")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          agent: {
            id: "a1",
            name: "SmokeMon",
            species_name: "Quadruped",
            level: 7,
            total_xp: 1,
            current_level_xp: 1,
            xp_to_next_level: 1,
            evolution_stage: "Trained",
            created_at: "2026-01-01T00:00:00Z",
          },
        }),
      });
    }
    if (url.includes("/api/moves") || url.includes("/skills")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ agent_level: 7, slot_capacity: 6, skills: [], total: 0 }),
      });
    }
    return route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
  });
  await page.goto("/battle-console");
  await expect(page.getByTestId("battle-scene-canvas")).toBeVisible();
  await expect(page.getByTestId("battle-move-panel")).toBeVisible();
  await expect(page.getByTestId("dialog-box")).toBeVisible();
});
```

Note: If battle-console currently 404s some mocked routes, widen mocks by reading the page’s real fetch URLs before finalizing the test (inspect `page.tsx` imports from `@/lib/api`).

- [ ] **Step 4: Integrate `BattleScene` into battle-console page**

- Mount canvas with `data-testid="battle-scene-canvas"`.
- Feed foe HP from active task progress if available; else `foeHp=1, foeHpMax=1` until a result exists, then drop foe HP on success.
- Keep existing move list DOM + testids; visually place them as the 2×2 menu under/beside the canvas.
- Use `DialogBox` for streaming status lines (map from existing status strings).
- Do not remove debug override panels; tuck into a pixel `<details>` still carrying `battle-debug-override`.

- [ ] **Step 5: Run new smoke + a slice of existing battle tests**

```bash
cd /home/sketch/Projects/Agentmon/frontend
node scripts/check_battle_scene.mjs
npx playwright test tests/battle-scene.spec.ts tests/battle-console.spec.ts --reporter=line
```

Expected: new smoke PASS; existing battle-console suite PASS (fix any broken selectors immediately — do not delete tests).

- [ ] **Step 6: Suggested commit** (only if user requests)

```bash
git add frontend/src/lib/battleScene.ts frontend/src/components/battle frontend/src/app/battle-console frontend/tests/battle-scene.spec.ts frontend/scripts/check_battle_scene.mjs
git commit -m "feat(ui): canvas battle scene on Battle Console"
```

---

### Task 7: Creature pages pixel pass + diegetic empties

**Files (modify each):**
- `frontend/src/app/agent-summary/page.tsx` (+ `summary.css`)
- `frontend/src/app/moves/page.tsx` (+ `moves.css`)
- `frontend/src/app/knowledge-dex/page.tsx` (+ `knowledge.css`)
- `frontend/src/app/unknown-quests/page.tsx` (+ `quests.css`)
- `frontend/src/app/brain-map/page.tsx` (+ related css)
- `frontend/src/app/evolution-lab/page.tsx`
- `frontend/src/app/avatar-studio/page.tsx`
- Append findings as discovered to `docs/superpowers/findings/2026-07-19-pixel-world-empty-panels.md`

**Interfaces:**
- Consumes: `PixelPanel`, `PixelEmptyState`/`EmptyState`, `StatBar`, `TypeBadge`
- Produces: each page uses pixel chrome; empty lists use diegetic copy; no API changes

- [ ] **Step 1: For each page, apply the same mechanical pass**

1. Wrap main sections in `PixelPanel` or add `pixel-panel` class to existing `summary-panel`.
2. Replace bare empty branches with `EmptyState` messages in-world, e.g. Moves:

```tsx
<EmptyState
  title="No moves learned!"
  message="Win battles in the Battle Arena to learn and equip moves."
/>
```

3. If a panel is empty because the API returned unexpected 404/shape errors, append a findings row — do not invent fake data.
4. Preserve every `data-testid`.

- [ ] **Step 2: Run creature-page Playwright targets**

```bash
cd /home/sketch/Projects/Agentmon/frontend
npx playwright test tests/moves.spec.ts tests/brain-map.spec.ts --reporter=line
```

Expected: PASS.

- [ ] **Step 3: Manual open checklist**

Open each creature route on `:3018` and confirm: pixel frames, no blank white void without empty copy, sidebar menu still works.

- [ ] **Step 4: Suggested commit** (only if user requests)

```bash
git add frontend/src/app/agent-summary frontend/src/app/moves frontend/src/app/knowledge-dex frontend/src/app/unknown-quests frontend/src/app/brain-map frontend/src/app/evolution-lab frontend/src/app/avatar-studio docs/superpowers/findings/2026-07-19-pixel-world-empty-panels.md
git commit -m "feat(ui): pixel pass for creature pages with diegetic empties"
```

---

### Task 8: Operator pages pixel pass (dense tables)

**Files (modify each):**
- `frontend/src/app/provider-lab/page.tsx`
- `frontend/src/app/audit-ledger/page.tsx` (+ `ledger.css`)
- `frontend/src/app/settings/page.tsx`
- `frontend/src/app/backup-restore/page.tsx`
- `frontend/src/app/permissions/page.tsx`
- `frontend/src/app/golden-eval-suite/page.tsx`
- `frontend/src/app/production-readiness/page.tsx`
- `frontend/src/app/codebase-graph/page.tsx`
- `frontend/src/app/onboarding/page.tsx` (if present and user-facing)
- CSS: ensure tables use `--font-pixel-body` at readable size (`font-size: 16px` minimum for table cells in `globals.css`):

```css
table,
.ledger-table,
.provider-lab table {
  font-family: var(--font-pixel-body);
  font-size: 16px;
  border-collapse: collapse;
}
th,
td {
  border: 2px solid var(--px-border);
  padding: 0.35rem 0.5rem;
}
```

**Interfaces:**
- Consumes: pixel primitives
- Produces: operator flows still work (probe, backup create, readiness display)

- [ ] **Step 1: Reskin each operator page** using Task 7 mechanical pass; keep control testids (`backup-create`, provider probe buttons, etc.).

- [ ] **Step 2: API smoke after UI change**

```bash
curl -sS -X POST http://127.0.0.1:8000/api/backup -H 'Content-Type: application/json' -d '{"label":"pixel-ui"}' | head -c 200
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3018/provider-lab
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3018/backup-restore
```

Expected: backup JSON with `backup_id`; pages `200`.

- [ ] **Step 3: Suggested commit** (only if user requests)

```bash
git add frontend/src/app/provider-lab frontend/src/app/audit-ledger frontend/src/app/settings frontend/src/app/backup-restore frontend/src/app/permissions frontend/src/app/golden-eval-suite frontend/src/app/production-readiness frontend/src/app/codebase-graph frontend/src/app/onboarding frontend/src/app/globals.css docs/superpowers/findings/2026-07-19-pixel-world-empty-panels.md
git commit -m "feat(ui): pixel pass for operator pages"
```

---

### Task 9: d3 graph palette restyle

**Files:**
- Modify Brain Map / Codebase Graph rendering modules (locate via `rg -n "d3\\.|from \\\"d3\\\"" frontend/src`)
- Likely: files under `frontend/src/app/brain-map/` and `frontend/src/app/codebase-graph/` or shared graph components

**Interfaces:**
- Consumes: CSS vars / hard-coded hex matching `--px-*`
- Produces: node/link colors from pixel palette; no layout algorithm rewrite

- [ ] **Step 1: Find d3 color constants**

```bash
cd /home/sketch/Projects/Agentmon/frontend
rg -n "stroke|fill|#[0-9a-fA-F]{3,6}|from \"d3\"" src/app/brain-map src/app/codebase-graph src/components | head -40
```

- [ ] **Step 2: Replace palette values** with ink `#1a1c2c`, accent `#29366f`, ok `#3e8948`, panel `#f4e4c1`. Keep positions/forces.

- [ ] **Step 3: Run brain-map tests**

```bash
npx playwright test tests/brain-map.spec.ts --reporter=line
```

Expected: PASS.

- [ ] **Step 4: Suggested commit** (only if user requests)

```bash
git add frontend/src/app/brain-map frontend/src/app/codebase-graph frontend/src/components
git commit -m "feat(ui): restyle d3 graphs to pixel palette"
```

---

### Task 10: Full regression + acceptance checklist

**Files:**
- Modify: `docs/superpowers/specs/2026-07-19-pixel-world-dashboard-design.md` (check acceptance boxes only if all true)
- Update: `.agent/CURRENT.md` / `OUTCOMES.md` at end of execution (not while planning)

- [ ] **Step 1: Run frontend Playwright suite**

```bash
cd /home/sketch/Projects/Agentmon/frontend
npx playwright test --reporter=line
```

Expected: all PASS. If failures are from intentional hub URL structure, fix product or tests without deleting coverage.

- [ ] **Step 2: Run hub + battle script checks**

```bash
node scripts/check_hub_routes.mjs
node scripts/check_battle_scene.mjs
```

Expected: both print `ok`.

- [ ] **Step 3: Acceptance walkthrough (manual)**

- [ ] All 17 routes show pixel chrome
- [ ] Hub canvas + menu reach Battle + one operator page
- [ ] Battle canvas + dialog + move panel visible
- [ ] Moves empty state diegetic when zero skills
- [ ] Backup create still works
- [ ] Findings file exists; any 404/sparse APIs logged
- [ ] No new game-engine dependency in `package.json`

- [ ] **Step 4: Suggested final commit** (only if user requests)

```bash
git add frontend docs/superpowers
git commit -m "feat(ui): complete Pixel World dashboard redesign"
```

---

## Spec coverage self-review

| Spec requirement | Task |
| --- | --- |
| Fonts + palette tokens all pages | Task 1 |
| Shared primitives / 9-slice panels | Task 2 |
| Diegetic empty states | Tasks 2, 7, 8 |
| Findings file for data bugs | Tasks 3, 7, 8 |
| Game-style hub + menu fallback + all routes reachable | Tasks 4–5 |
| Trainer card overlay data from Home | Task 5 |
| Canvas battle scene | Task 6 |
| Creature pages reskin | Task 7 |
| Operator pages dense pixel chrome | Task 8 |
| d3 restyle | Task 9 |
| Preserve testids / Playwright green | Tasks 5–6, 10 |
| No game engine / no backend changes | Global constraints |
| Freeze abandoned / progressive rollout | Task order 1→10 |

## Placeholder scan

No TBD/TODO remaining in task steps. Font second-face fallback is explicit (Pixelify Sans). Battle mock URLs must be aligned to real `@/lib/api` calls during Task 6 Step 3 if the sample mocks miss a route.
