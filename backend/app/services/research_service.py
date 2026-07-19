"""Research Agent pipeline: resolve unknowns into verified knowledge graph nodes."""

from __future__ import annotations

import logging
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

import kuzu

from app.schemas.research import (
    ResearchClaimSummary,
    ResearchDetailSummary,
    ResearchResolveResponse,
    ResearchSourceSummary,
    UnknownQuestItem,
    UnknownQuestListResponse,
)
from app.schemas.validation_schemas import (
    KnowledgeClaimDraft,
    KnowledgeGraphUpdate,
    ResearchEvaluationResult,
    ResearchResult,
    SourceDraft,
    contains_prompt_injection,
)
from app.services.provider_service import ProviderService, StructuredOutputError
from app.services.xp_service import apply_xp_to_agent
from app.audit.logger import AuditLogger

RESEARCH_XP_REWARD = 15

logger = logging.getLogger(__name__)

_RESEARCH_SYSTEM = (
    "You are the Research Agent. Investigate the unknown and return JSON with keys: "
    "explanation, summary, confidence, claims (array of {claim_text, confidence}), "
    "sources (array of {title, url, source_type, excerpt}). "
    "Simulate credible sources when web access is unavailable; cite plausible references."
)
_RESEARCH_EVAL_SYSTEM = (
    "You are the Research Evaluator. Decide if research resolves the unknown. "
    "Return JSON with: resolves_unknown (bool), quality_score (0-100), verdict, "
    "issues (string array), approved (bool)."
)
_KG_EVAL_SYSTEM = (
    "You are the Knowledge Graph Evaluator. Validate proposed knowledge for graph commit. "
    "Return JSON with: approved (bool), claims (array of {claim_text, confidence, domain}), "
    "sources (array of {title, url, source_type}), notes (string array), "
    "rejection_reason (string or null)."
)


class UnknownNotFoundError(Exception):
    pass


class UnknownNotResearchableError(Exception):
    pass


class AgentNotFoundError(Exception):
    pass


class ChatProviderUnavailableError(Exception):
    pass


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ResearchService:
    def __init__(
        self,
        sqlite: sqlite3.Connection,
        kuzu: kuzu.Connection,
        provider_service: ProviderService,
    ) -> None:
        self._sqlite = sqlite
        self._kuzu = kuzu
        self._providers = provider_service

    def list_unknowns(self) -> UnknownQuestListResponse:
        rows = self._sqlite.execute(
            """
            SELECT
                id, task_id, description, unknown_type, priority, status,
                researchable, skill_candidate, research_result_id,
                created_at, updated_at
            FROM unknowns
            ORDER BY
                CASE status
                    WHEN 'queued' THEN 0
                    WHEN 'researching' THEN 1
                    WHEN 'failed' THEN 2
                    ELSE 3
                END,
                created_at ASC
            """
        ).fetchall()

        items: list[UnknownQuestItem] = []
        for row in rows:
            research = None
            if row["research_result_id"]:
                research = self._load_research_detail(row["research_result_id"])
            items.append(
                UnknownQuestItem(
                    id=row["id"],
                    task_id=row["task_id"],
                    description=row["description"],
                    unknown_type=row["unknown_type"],
                    priority=row["priority"],
                    status=row["status"],
                    researchable=bool(row["researchable"]),
                    skill_candidate=bool(row["skill_candidate"]),
                    created_at=row["created_at"],
                    updated_at=row["updated_at"],
                    research=research,
                )
            )
        return UnknownQuestListResponse(unknowns=items, total=len(items))

    async def resolve_unknown(self, unknown_id: str) -> ResearchResolveResponse:
        row = self._sqlite.execute(
            "SELECT * FROM unknowns WHERE id = ?", (unknown_id,)
        ).fetchone()
        if row is None:
            raise UnknownNotFoundError(f"unknown {unknown_id} not found")
        if not row["researchable"]:
            raise UnknownNotResearchableError("unknown is not researchable")
        if row["status"] == "resolved":
            return ResearchResolveResponse(
                unknown_id=unknown_id,
                status="resolved",
                research_result_id=row["research_result_id"],
                message="already resolved",
            )
        if row["status"] == "researching":
            return ResearchResolveResponse(
                unknown_id=unknown_id,
                status="researching",
                message="research already in progress",
            )

        agent = self._get_active_agent()
        provider = self._get_chat_provider()
        now = _utc_now()

        self._sqlite.execute(
            "UPDATE unknowns SET status = 'researching', updated_at = ? WHERE id = ?",
            (now, unknown_id),
        )
        self._sqlite.commit()

        research_result: ResearchResult | None = None
        eval_result: ResearchEvaluationResult | None = None
        kg_update: KnowledgeGraphUpdate | None = None

        try:
            research_result = self._run_research_agent(provider, row["description"])
            # External/provider content is data — scan before any Brain write.
            scan_blobs = [
                research_result.explanation,
                research_result.summary,
                *[c.claim_text for c in research_result.claims],
                *[f"{s.title}\n{s.excerpt}" for s in research_result.sources],
            ]
            if any(contains_prompt_injection(blob) for blob in scan_blobs if blob):
                AuditLogger(self._sqlite).log(
                    actor="system",
                    action="prompt_injection_blocked",
                    resource=unknown_id,
                    details={"path": "research_resolve", "mutation": False},
                    outcome="blocked",
                )
                self._revert_unknown_status(
                    unknown_id, "queued", "prompt injection pattern in research content"
                )
                return ResearchResolveResponse(
                    unknown_id=unknown_id,
                    status="queued",
                    message="prompt injection pattern rejected in research content; no state mutation",
                )
            eval_result = self._run_research_evaluator(
                provider, row["description"], research_result
            )
            kg_update = self._run_kg_evaluator(provider, row["description"], research_result)
        except StructuredOutputError as exc:
            # intentional degraded branch: re-queue unknown; no XP / graph write
            logger.warning(
                "Research structured output failed for unknown %s provider=%s schema=%s: %s",
                unknown_id,
                getattr(exc, "provider_id", None),
                getattr(exc, "schema_name", None),
                exc,
            )
            self._revert_unknown_status(unknown_id, "queued", str(exc))
            return ResearchResolveResponse(
                unknown_id=unknown_id,
                status="queued",
                message=f"structured output error: {exc}",
            )
        except Exception as exc:
            self._revert_unknown_status(unknown_id, "queued", str(exc))
            return ResearchResolveResponse(
                unknown_id=unknown_id,
                status="queued",
                message=f"research pipeline error: {exc}",
            )

        if (
            not eval_result.approved
            or not eval_result.resolves_unknown
            or not kg_update.approved
        ):
            reason = "validation rejected"
            if eval_result and not eval_result.approved:
                reason = eval_result.verdict
            elif kg_update and not kg_update.approved:
                reason = kg_update.rejection_reason or "knowledge graph rejected"
            self._revert_unknown_status(unknown_id, "failed", reason)
            return ResearchResolveResponse(
                unknown_id=unknown_id,
                status="failed",
                message=reason,
            )

        return self._commit_success(
            unknown_id=unknown_id,
            unknown_row=row,
            agent=agent,
            research_result=research_result,
            kg_update=kg_update,
        )

    def _commit_success(
        self,
        *,
        unknown_id: str,
        unknown_row: sqlite3.Row,
        agent: sqlite3.Row,
        research_result: ResearchResult,
        kg_update: KnowledgeGraphUpdate,
    ) -> ResearchResolveResponse:
        now = _utc_now()
        research_id = str(uuid.uuid4())
        xp_event_id = str(uuid.uuid4())

        claims = kg_update.claims
        if not claims:
            claims = [
                KnowledgeClaimDraft(
                    claim_text=c.claim_text,
                    confidence=c.confidence,
                    domain="general",
                )
                for c in research_result.claims
            ]
        sources = kg_update.sources
        if not sources:
            sources = [
                SourceDraft(title=s.title, url=s.url, source_type=s.source_type)
                for s in research_result.sources
            ]

        self._sqlite.execute("BEGIN")
        try:
            self._sqlite.execute(
                """
                UPDATE unknowns
                SET status = 'resolved', research_result_id = ?, updated_at = ?
                WHERE id = ?
                """,
                (research_id, now, unknown_id),
            )
            self._sqlite.execute(
                """
                INSERT INTO xp_ledger (
                    id, agent_id, task_id, event_type, xp_delta, reason, created_at
                ) VALUES (?, ?, ?, 'research_reward', ?, ?, ?)
                """,
                (
                    xp_event_id,
                    agent["id"],
                    unknown_row["task_id"],
                    RESEARCH_XP_REWARD,
                    f"research resolved unknown {unknown_id}",
                    now,
                ),
            )
            total, current, level = apply_xp_to_agent(
                agent["total_xp"],
                agent["current_level_xp"],
                agent["level"],
                RESEARCH_XP_REWARD,
            )
            self._sqlite.execute(
                """
                UPDATE agents SET total_xp = ?, current_level_xp = ?, level = ?, updated_at = ?
                WHERE id = ?
                """,
                (total, current, level, now, agent["id"]),
            )
            self._persist_kuzu(
                unknown_id=unknown_id,
                agent_id=agent["id"],
                research_id=research_id,
                research_result=research_result,
                kg_update=kg_update,
                xp_event_id=xp_event_id,
                agent_level=level,
                agent_total_xp=total,
                agent_current_level_xp=current,
                completed_at=now,
            )
            self._sqlite.commit()
        except Exception:
            self._sqlite.rollback()
            self._revert_unknown_status(unknown_id, "queued", "commit failed")
            raise

        return ResearchResolveResponse(
            unknown_id=unknown_id,
            status="resolved",
            xp_delta=RESEARCH_XP_REWARD,
            research_result_id=research_id,
            message="research validated and committed",
        )

    def _persist_kuzu(
        self,
        *,
        unknown_id: str,
        agent_id: str,
        research_id: str,
        research_result: ResearchResult,
        kg_update: KnowledgeGraphUpdate,
        xp_event_id: str,
        agent_level: int,
        agent_total_xp: int,
        agent_current_level_xp: int,
        completed_at: str,
    ) -> None:
        self._kuzu.execute(
            """
            CREATE (r:ResearchResult {
                id: $id, unknown_id: $unknown_id, agent_id: $agent_id,
                explanation: $explanation, summary: $summary,
                confidence: $confidence, status: 'committed', created_at: $ts
            })
            """,
            {
                "id": research_id,
                "unknown_id": unknown_id,
                "agent_id": agent_id,
                "explanation": research_result.explanation,
                "summary": research_result.summary,
                "confidence": research_result.confidence,
                "ts": completed_at,
            },
        )
        self._kuzu.execute(
            """
            MATCH (u:Unknown {id: $unknown_id}), (r:ResearchResult {id: $research_id})
            CREATE (u)-[:UNKNOWN_RESOLVED_BY_RESEARCH {resolved_at: $ts}]->(r)
            """,
            {"unknown_id": unknown_id, "research_id": research_id, "ts": completed_at},
        )
        self._kuzu.execute(
            "MATCH (u:Unknown {id: $id}) SET u.status = 'resolved'",
            {"id": unknown_id},
        )

        claims = kg_update.claims
        if not claims:
            claims = [
                KnowledgeClaimDraft(
                    claim_text=c.claim_text,
                    confidence=c.confidence,
                    domain="general",
                )
                for c in research_result.claims
            ]
        sources = kg_update.sources
        if not sources:
            sources = [
                SourceDraft(title=s.title, url=s.url, source_type=s.source_type)
                for s in research_result.sources
            ]

        claim_ids: list[str] = []
        for claim in claims:
            claim_id = str(uuid.uuid4())
            claim_ids.append(claim_id)
            self._kuzu.execute(
                """
                CREATE (k:KnowledgeClaim {
                    id: $id, claim_text: $text, confidence: $conf,
                    domain: $domain, created_at: $ts
                })
                """,
                {
                    "id": claim_id,
                    "text": claim.claim_text,
                    "conf": claim.confidence,
                    "domain": claim.domain,
                    "ts": completed_at,
                },
            )
            self._kuzu.execute(
                """
                MATCH (r:ResearchResult {id: $research_id}), (k:KnowledgeClaim {id: $claim_id})
                CREATE (r)-[:RESEARCH_CREATED_KNOWLEDGE {created_at: $ts}]->(k)
                """,
                {"research_id": research_id, "claim_id": claim_id, "ts": completed_at},
            )

        source_ids: list[str] = []
        for source in sources:
            source_id = str(uuid.uuid4())
            source_ids.append(source_id)
            self._kuzu.execute(
                """
                CREATE (s:Source {
                    id: $id, title: $title, url: $url,
                    source_type: $stype, retrieved_at: $ts, created_at: $ts
                })
                """,
                {
                    "id": source_id,
                    "title": source.title,
                    "url": source.url,
                    "stype": source.source_type,
                    "ts": completed_at,
                },
            )

        for claim_id, source_id in zip(claim_ids, source_ids, strict=False):
            self._kuzu.execute(
                """
                MATCH (k:KnowledgeClaim {id: $claim_id}), (s:Source {id: $source_id})
                CREATE (k)-[:KNOWLEDGE_SUPPORTED_BY_SOURCE {linked_at: $ts}]->(s)
                """,
                {"claim_id": claim_id, "source_id": source_id, "ts": completed_at},
            )

        self._kuzu.execute(
            """
            MATCH (a:Agent {id: $agent_id})
            SET a.total_xp = $total_xp, a.current_level_xp = $current_xp, a.level = $level
            """,
            {
                "agent_id": agent_id,
                "total_xp": agent_total_xp,
                "current_xp": agent_current_level_xp,
                "level": agent_level,
            },
        )
        self._kuzu.execute(
            """
            CREATE (x:XPEvent {
                id: $id, agent_id: $agent_id, xp_delta: $delta,
                event_type: 'research_reward', created_at: $ts
            })
            """,
            {
                "id": xp_event_id,
                "agent_id": agent_id,
                "delta": RESEARCH_XP_REWARD,
                "ts": completed_at,
            },
        )

    def _load_research_detail(self, research_result_id: str) -> ResearchDetailSummary | None:
        row = self._kuzu.execute(
            """
            MATCH (r:ResearchResult {id: $id})
            RETURN r.explanation, r.summary, r.confidence
            """,
            {"id": research_result_id},
        )
        if not row.has_next():
            return None
        explanation, summary, confidence = row.get_next()

        claim_rows = self._kuzu.execute(
            """
            MATCH (r:ResearchResult {id: $id})-[:RESEARCH_CREATED_KNOWLEDGE]->(k:KnowledgeClaim)
            RETURN k.claim_text, k.confidence
            """,
            {"id": research_result_id},
        )
        claims: list[ResearchClaimSummary] = []
        while claim_rows.has_next():
            text, conf = claim_rows.get_next()
            claims.append(ResearchClaimSummary(claim_text=str(text), confidence=str(conf)))

        source_rows = self._kuzu.execute(
            """
            MATCH (r:ResearchResult {id: $id})-[:RESEARCH_CREATED_KNOWLEDGE]->(:KnowledgeClaim)
                  -[:KNOWLEDGE_SUPPORTED_BY_SOURCE]->(s:Source)
            RETURN DISTINCT s.title, s.url, s.source_type
            """,
            {"id": research_result_id},
        )
        sources: list[ResearchSourceSummary] = []
        while source_rows.has_next():
            title, url, stype = source_rows.get_next()
            sources.append(
                ResearchSourceSummary(
                    title=str(title),
                    url=str(url or ""),
                    source_type=str(stype),
                )
            )

        return ResearchDetailSummary(
            research_result_id=research_result_id,
            explanation=str(explanation),
            summary=str(summary),
            confidence=str(confidence),
            claims=claims,
            sources=sources,
        )

    def _revert_unknown_status(self, unknown_id: str, status: str, _reason: str) -> None:
        now = _utc_now()
        self._sqlite.execute(
            "UPDATE unknowns SET status = ?, updated_at = ? WHERE id = ?",
            (status, now, unknown_id),
        )
        self._sqlite.commit()

    def _get_active_agent(self) -> sqlite3.Row:
        row = self._sqlite.execute(
            "SELECT * FROM agents ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if row is None:
            raise AgentNotFoundError("no active agent; complete Origin Sequence first")
        return row

    def _get_chat_provider(self) -> dict[str, Any]:
        provider = self._providers.get_active_provider("chat")
        if provider is None:
            raise ChatProviderUnavailableError("no active chat provider configured")
        return provider

    def _run_research_agent(
        self, provider: dict[str, Any], description: str
    ) -> ResearchResult:
        user_prompt = f"Unknown to research:\n{description}"
        return self._providers.request_structured_output(
            provider, "ResearchResult", user_prompt, system_prompt=_RESEARCH_SYSTEM
        )

    def _run_research_evaluator(
        self,
        provider: dict[str, Any],
        description: str,
        research: ResearchResult,
    ) -> ResearchEvaluationResult:
        user_prompt = (
            f"Unknown:\n{description}\n\nResearch output:\n{research.model_dump_json()}"
        )
        return self._providers.request_structured_output(
            provider,
            "ResearchEvaluationResult",
            user_prompt,
            system_prompt=_RESEARCH_EVAL_SYSTEM,
        )

    def _run_kg_evaluator(
        self,
        provider: dict[str, Any],
        description: str,
        research: ResearchResult,
    ) -> KnowledgeGraphUpdate:
        user_prompt = (
            f"Unknown:\n{description}\n\nProposed research:\n{research.model_dump_json()}"
        )
        return self._providers.request_structured_output(
            provider,
            "KnowledgeGraphUpdate",
            user_prompt,
            system_prompt=_KG_EVAL_SYSTEM,
        )
