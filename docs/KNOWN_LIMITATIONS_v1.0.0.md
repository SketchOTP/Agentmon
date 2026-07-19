# Known Limitations — v1.0.0-rc.1

Honest RC scope. Do **not** treat these as bugs unless qualification contract says otherwise.

## Release status

- **v1.0.0-rc.1** — release candidate, not final v1.0.0
- **D-117 Path D active** — exact-response production authority limited; final tag blocked (`AGENTMON_V1_BLOCKED_D117_PENDING`) until disposition
- Do not modify deployment `erpd-d048060bd00daaadff54ebd3` from packaging harness

## UI placeholders

Some routes remain stub/placeholder while APIs exist:

- Home dashboard polish
- Codebase Graph visualization
- Evolution Lab (partial)
- Avatar Studio (partial)
- Settings (partial)

Use operator/API paths for governed actions.

## Provider dependencies

- No cloud-hosted AgentMon backend in RC
- Embeddings/image optional — features skip when offline
- RouterBot/LM Studio setup is operator responsibility

## Platform

- Windows release layout produced from Linux build script — not Windows-installer signed
- No production systemd/Windows service in box

## Testing

- Golden Eval and release matrix are qualification tools, not end-user features
- Soak default 8h; use `--minutes 1` for CI proof only

## Not in RC

- Permanent exact-response authority (Path A)
- Multi-user RBAC beyond operator/main_agent
- Hosted fleet management

See [RELEASE_NOTES_v1.0.0-rc.1.md](RELEASE_NOTES_v1.0.0-rc.1.md).
