# User Guide — Monster / Creature Experience

AgentMon presents a diegetic **Monster** world: your creature learns from battles, earns XP, and evolves — but cannot rewrite its own governance.

## What you do

1. Complete **Origin** once to birth your AgentMon.
2. Submit **battles** (tasks) from the Battle Console.
3. Watch XP, moves, and knowledge update on the dashboard.
4. Equip **moves** and approved **skills** — the agent cannot self-grant these.

## What the creature cannot do

- Change permissions or provider settings
- Restore backups or run destructive shell commands (unless operator granted — default deny)
- Enable exact-response production authority
- Award itself XP or badge upgrades

## Battles and evaluation

Ordinary prompts flow: battle → Task Evaluator → Truth Auditor → XP/Brain updates. High-risk domains (medical, legal, shell execution, etc.) trigger extra governance — you may see information-only answers or blocked attempts.

## Avatar and evolution

Image generation requires a configured image provider. Post-battle evolution runs through governed pipelines; some Evolution Lab UI routes are **placeholders** in v1.0.0-rc.1.

## Local-first privacy

Your SQLite database and avatars stay on disk under `AGENTMON_DATA_DIR`. LLM traffic only leaves the machine when you configure providers. See [PRIVACY.md](PRIVACY.md).

## When something fails

See [TROUBLESHOOTING.md](TROUBLESHOOTING.md). Operator-facing tools (backups, Provider Lab) are in [OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

## RC honesty

This guide describes v1.0.0-rc.1 behavior. Final v1.0.0 waits on D-117 disposition. See [KNOWN_LIMITATIONS_v1.0.0.md](KNOWN_LIMITATIONS_v1.0.0.md).
