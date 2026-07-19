# AgentMon "Pixel World" Dashboard Redesign

**Status:** Written 2026-07-19; awaiting user review before implementation plan  
**Date:** 2026-07-19  
**Related:** Replaces v1.0.0-rc.1 UI freeze as the active frontend workstream (freeze abandoned by explicit user decision)

## Problem

The current dashboard is a conventional web admin UI (`data-theme="monster"`, Segoe/system fonts, soft cards). Half the routes surface empty or sparse panels. The product identity is a creature-mind that experiences its runtime as a lived Pokémon-like world; the UI does not look or feel like that world.

## Goals

1. Reskin **all 17** dashboard routes with a GBA / Switch-era pixel-game aesthetic applied consistently.
2. Replace Home with a **game-style main-menu hub** (town-map / door destinations).
3. Give **Battle Console** a canvas-rendered battle scene.
4. Keep data-dense operator pages readable; they get the full pixel treatment without becoming fake low-res hardware screens.
5. Ship **diegetic empty states** for every panel that can be empty; log data bugs for a separate fix pass (do not fix backend wiring inline).

## Non-goals

- Sound, music, or haptic feedback
- Animations beyond simple sprite idle / blink
- Fixing backend data bugs or adding new APIs (findings file only)
- Changing Playwright `data-testid` contracts
- Game-engine dependencies (Phaser, Pixi, Godot, etc.)
- Restoring or defending the v1.0.0-rc.1 UI freeze

## Visual direction

**Inspiration:** Game Boy Advance Pokémon games and modern Nintendo Switch pixel Pokémon-likes (chunky panels, clear menus, readable UI at game scale — not strict 4-color GBC hardware fidelity).

**Applied across every page:**

| Layer | Decision |
| --- | --- |
| Fonts | Bundled local pixel fonts: display (menus/headings) + body (data tables). No CDN. |
| Palette | Warm parchment / cream panels, deep navy text, section accents (battle red/orange, brain purple, knowledge teal, etc.) via CSS tokens replacing `monster` theme |
| Frames | Pokémon-style 9-slice pixel borders; hard shadows; no soft radius, blur, or glossy gradients |
| Sprites | `image-rendering: pixelated`; reuse existing 64×64 avatar PNGs under the data dir |
| Density | Creature pages can be scene-like; operator pages keep modern information density inside pixel chrome |

## Architecture

### Design system (all pages)

New shared primitives under `frontend/src/components/pixel/` (names indicative):

- `PixelPanel` — 9-slice bordered window
- `PixelButton` — chunky menu button
- `StatBar` — HP-style bar for XP, readiness, confidence
- `TypeBadge` — small colored chip
- `DialogBox` — bottom dialog with ▼ advance affordance
- `PixelEmptyState` — in-world empty copy + optional small sprite

Existing ~40 panel components keep their fetch/logic; they are re-dressed with these primitives. `globals.css` becomes the token source of truth. `EmptyState` / `LoadingState` / `ErrorState` gain pixel variants or wrappers so pages stay consistent.

### Hub (replaces Home `/`)

- Canvas tile scene: small room/overworld with the agent avatar sprite.
- Destinations as labeled pixel doors/buildings. Every route in `DASHBOARD_ROUTES` except `/` (Home itself) must be reachable from the hub in one action via either a door or the compact menu (doors may surface a curated “primary” set; the menu lists the full set).
- Input: mouse/touch click + keyboard (arrows + Enter).
- Always-available compact game-menu list fallback so every route remains reachable (a11y + recovery if canvas fails).
- Trainer-card overlay: name, level, XP bar, living state / brain health summary, recent battles — data currently on Home moves here.

### Battle Console (canvas battle scene)

- Layout: foe (task) top-right + HP bar; agent bottom-left; bottom dialog stream; 2×2 move menu.
- Hand-rolled canvas: tile map + sprite blit (~200 lines); no game engine package.
- All actions continue through existing battle/task APIs; canvas is presentation only.
- Preserve existing `data-testid`s on interactive controls (menu buttons may wrap canvas-adjacent DOM or overlay DOM for tests).

### Other pages (pixel chrome, modern bones)

Routes: Agent Summary, Moves, Knowledge Dex, Unknown Quests, Brain Map, Codebase Graph, Evolution Lab, Avatar Studio, Provider Lab, Audit Ledger, Settings, Backup/Restore, Permissions, Golden Eval Suite, Production Readiness, Onboarding (as applicable).

- Full pixel fonts, frames, palette, menu chrome.
- Tables become pixel-bordered grids; keep columns and density.
- `d3` graphs (Brain Map, Codebase Graph) restyled to the palette; not rewritten as canvas games.
- Each empty-capable panel gets a diegetic empty state.

### Empty-state and findings policy

- **Genuinely no data** → diegetic empty UI in this workstream.
- **Suspected wiring / API / bug** → append to `docs/superpowers/findings/2026-07-19-pixel-world-empty-panels.md` (or equivalent) with route, panel, request, observed response; **do not** fix in the same PR/pass unless trivial and required for the reskin to mount.

Known sparse signals at design time (illustrative, not exhaustive):

- `/api/moves` returns zero skills
- `/api/brain-map?view=overview` returns empty nodes/edges
- Several guessed REST paths 404; pages may already use different real endpoints — verify per page during implementation

## Tech choices

| Choice | Rationale |
| --- | --- |
| Hand-rolled canvas for hub + battle | Matches requested fidelity without new runtime dependency |
| CSS tokens + local fonts for everything else | Consistent, maintainable, local-first |
| Keep `d3` | Already installed; restyle only |
| Preserve `data-testid` | Existing Playwright suite remains the contract |
| No backend changes | Scope stays frontend visual + empty-state UX |

## Testing

1. Existing Playwright specs must keep passing (testid-preserving edits).
2. New smoke: hub keyboard/click navigation reaches at least Battle Console and one operator page.
3. New smoke: Battle Console exposes move menu / dialog region via stable testids and completes one scripted interaction path if a harness already exists; otherwise menu-visible smoke only.
4. Manual visual check on a short creature-page list and one dense operator page (Provider Lab or Audit Ledger).

## Rollout order

1. Foundation: fonts, tokens, primitives, global chrome / nav shell
2. Hub (`/`)
3. Battle Console
4. Creature pages: Agent Summary, Moves, Knowledge Dex, Unknown Quests, Brain Map, Evolution Lab, Avatar Studio
5. Operator pages: remaining routes
6. Findings file freeze + acceptance checklist

App must remain usable after each step (progressive reskin, not big-bang blank).

## Acceptance criteria

- [x] All 17 dashboard routes use the pixel design system (fonts, panels, buttons, empty states).
- [x] Home is a game-style hub with canvas scene + menu fallback; destinations reach real routes.
- [x] Battle Console is a canvas battle scene wired to existing APIs.
- [x] Operator pages remain dense and operable; no functional regression on create/list/probe/backup flows.
- [x] Diegetic empty states exist for empty-capable panels touched in this work.
- [x] Empty-panel findings logged for suspected data bugs; no drive-by backend scope creep.
- [x] Existing Playwright suite green; new hub + battle smokes green.
- [x] No new game-engine dependency; fonts bundled locally.

## Risks

| Risk | Mitigation |
| --- | --- |
| Canvas a11y | Parallel DOM menu + keyboard; testids on DOM controls |
| Dense tables hard to read in pixel fonts | Dedicated body pixel font sized for tables; operator pages may use slightly larger scale |
| Scope balloon on 17 pages | Stick to rollout order; stop when acceptance met |
| Soak / release process still running in parallel | Frontend-only; do not kill soak; do not claim RC qualification from this work |

## Open decisions (resolved in brainstorm)

| Topic | Decision |
| --- | --- |
| Scope | Reskin all pages first |
| Fidelity | GBA + Switch pixel inspiration across all pages (not strict GBC 4-color) |
| Freeze | Abandoned; this is the active workstream |
| Nav | Game-style hub main menu |
| Empties | Diegetic empty states; data bugs logged separately |
| Tech fork | Canvas scenes for hub + battle; CSS system elsewhere |
