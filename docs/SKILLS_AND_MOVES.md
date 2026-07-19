# Skills and Moves

## Moves

Moves are equipped capabilities shown on the creature dashboard. Transitions are validated server-side; invalid equip attempts return 4xx.

## Skills

Skills come from:

- Operator-approved Skillsmith proposals
- Seeded/golden fixtures (dev/qualification)

**Inactive by default:** proposals are not auto-activated.

## Permissions

| Actor | Typical access |
| --- | --- |
| operator | `modify_skills` |
| main_agent | read-only; cannot self-activate |

## Tombstones

Retired skills leave tombstones to block duplicate proposals.

## Golden eval linkage

Golden Eval Suite measures competency gaps; remediation campaigns may propose skill changes — still operator-governed.

## RC limitations

Some Skillsmith UI polish and Evolution Lab integration remain partial in v1.0.0-rc.1.
