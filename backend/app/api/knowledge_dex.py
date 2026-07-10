"""Knowledge Dex API — KuzuDB claims and sources."""

from __future__ import annotations

import kuzu
from fastapi import APIRouter, Depends, Request

from app.schemas.knowledge_dex import (
    KnowledgeDexClaim,
    KnowledgeDexResponse,
    KnowledgeDexSource,
)

router = APIRouter(prefix="/api/knowledge-dex", tags=["knowledge-dex"])


def _kuzu(request: Request) -> kuzu.Connection:
    return request.app.state.kuzu


@router.get("", response_model=KnowledgeDexResponse)
def list_knowledge_dex(
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> KnowledgeDexResponse:
    claim_rows = kuzu_conn.execute(
        """
        MATCH (k:KnowledgeClaim)
        RETURN k.id, k.claim_text, k.confidence, k.domain, k.created_at
        ORDER BY k.created_at DESC
        """
    )

    claims: list[KnowledgeDexClaim] = []
    while claim_rows.has_next():
        claim_id, text, confidence, domain, created_at = claim_rows.get_next()
        source_rows = kuzu_conn.execute(
            """
            MATCH (k:KnowledgeClaim {id: $id})-[:KNOWLEDGE_SUPPORTED_BY_SOURCE]->(s:Source)
            RETURN s.id, s.title, s.url, s.source_type, s.retrieved_at
            """,
            {"id": str(claim_id)},
        )
        sources: list[KnowledgeDexSource] = []
        while source_rows.has_next():
            sid, title, url, stype, retrieved = source_rows.get_next()
            sources.append(
                KnowledgeDexSource(
                    id=str(sid),
                    title=str(title),
                    url=str(url or ""),
                    source_type=str(stype),
                    retrieved_at=str(retrieved) if retrieved else None,
                )
            )
        claims.append(
            KnowledgeDexClaim(
                id=str(claim_id),
                claim_text=str(text),
                confidence=str(confidence),
                domain=str(domain),
                created_at=str(created_at),
                sources=sources,
            )
        )

    return KnowledgeDexResponse(claims=claims, total=len(claims))
