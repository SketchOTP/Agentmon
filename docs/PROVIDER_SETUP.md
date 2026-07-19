# Provider Setup

AgentMon calls LLM and embedding providers you configure. Without providers, chat/eval/image features degrade predictably.

## Where to configure

**Provider Lab** (operator UI) and persisted rows in `provider_configs` (SQLite).

## Typical layouts

| Role | Suggested route |
| --- | --- |
| Main agent | RouterBot review route or local LM Studio |
| Task Evaluator | Strong structured-output tier (A/B) |
| Truth Auditor | Strong tier — never weak fallback as final judge |
| Embeddings | LM Studio OpenAI-compatible `/embeddings` |
| Image | Optional; avatar generation skips if absent |

## RouterBot + LM Studio failsafe

Default config supports RouterBot gateway with LM Studio local failsafe (see `backend/app/config.py`). Set `AGENTMON_ROUTERBOT_API_KEY` when using RouterBot.

## What leaves your machine

- HTTP(S) to configured `base_url` endpoints
- Prompt and completion payloads for battles/evaluations you trigger
- No telemetry channel ships in v1.0.0-rc.1 beyond your provider logs

## Probes

Startup runs capability probes and records results in audit log. Embedding offline → search degrades; SQLite remains authoritative.

## Exact-response (Path D)

Exact-response production is a **separate** authorized mode under D-117 Path D. Do not enable for ordinary use. Kill switch: Provider Lab → Exact Response Production panel.

## Security

Store API keys via environment or secret refs — never commit `.env`. Backups exclude raw secrets when configured correctly.

See [SECURITY_AND_PERMISSIONS.md](SECURITY_AND_PERMISSIONS.md).
