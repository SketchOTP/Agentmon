"""Brain Map API — scoped KuzuDB graph views."""

from __future__ import annotations

from typing import Any

import kuzu
from fastapi import APIRouter, Depends, Query, Request

from app.schemas.brain_map import BrainMapEdge, BrainMapNode, BrainMapResponse

router = APIRouter(prefix="/api/brain-map", tags=["brain-map"])

ACTIVE_VIEWS = frozenset({"task-neighborhood", "skill-graph"})
STUB_VIEWS = frozenset(
    {
        "unknown-graph",
        "knowledge-cluster",
        "evolution-trail",
        "provider-graph",
        "stale-node",
        "duplicate-cluster",
        "conflict",
        "avatar-lineage",
    }
)
ALL_VIEWS = ACTIVE_VIEWS | STUB_VIEWS

DEFAULT_MAX_NODES = 50
MAX_MAX_NODES = 200

_NAME_KEYS = ("name", "description", "claim_text", "summary", "verdict", "domain", "title")


def _kuzu(request: Request) -> kuzu.Connection:
    return request.app.state.kuzu


def _node_tables(request: Request) -> set[str]:
    summary = getattr(request.app.state, "kuzu_summary", None) or {}
    return set(summary.get("nodes", []))


def _display_name(props: dict[str, Any], label: str, node_id: str) -> str:
    for key in _NAME_KEYS:
        value = props.get(key)
        if value:
            return str(value)[:120]
    return f"{label}:{node_id[:8]}"


def _clean_props(raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in raw.items():
        if key.startswith("_") or value is None:
            continue
        out[key] = value
    return out


def _node_from_raw(raw: dict[str, Any]) -> BrainMapNode | None:
    node_id = raw.get("id")
    if not node_id:
        return None
    label = str(raw.get("_label", "Unknown"))
    props = _clean_props(raw)
    return BrainMapNode(
        id=str(node_id),
        label=label,
        display_name=_display_name(props, label, str(node_id)),
        properties=props,
    )


def _edge_key(source: str, target: str, rel_type: str) -> str:
    return f"{source}|{target}|{rel_type}"


def _rel_props(raw: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in raw.items() if not k.startswith("_") and v is not None}


def _safe_execute(
    kuzu_conn: kuzu.Connection,
    query: str,
    params: dict[str, Any] | None = None,
) -> Any | None:
    try:
        return kuzu_conn.execute(query, params or {})
    except RuntimeError:
        return None


def _matches_search(node: BrainMapNode, needle: str) -> bool:
    if needle in node.display_name.lower():
        return True
    blob = " ".join(str(v) for v in node.properties.values()).lower()
    return needle in blob


def _matches_confidence(node: BrainMapNode, confidence: str) -> bool:
    if "confidence" not in node.properties:
        return True
    return str(node.properties["confidence"]).lower() == confidence.lower()


def _add_node(store: dict[str, BrainMapNode], raw: dict[str, Any]) -> None:
    node = _node_from_raw(raw)
    if node and node.id not in store:
        store[node.id] = node


def _add_edge(
    edges: dict[str, BrainMapEdge],
    *,
    source: str,
    target: str,
    rel_type: str,
    rel_raw: dict[str, Any] | None = None,
) -> None:
    if not source or not target or source == target:
        return
    key = _edge_key(source, target, rel_type)
    if key in edges:
        return
    edges[key] = BrainMapEdge(
        source=source,
        target=target,
        rel_type=rel_type,
        properties=_rel_props(rel_raw or {}),
    )


def _edge_endpoints(rel_raw: dict[str, Any], left_id: str, right_id: str) -> tuple[str, str]:
    # ponytail: Agent is first Kuzu node table (table id 0)
    if rel_raw.get("_src", {}).get("table") == 0:
        return left_id, right_id
    return right_id, left_id


def _fetch_task_neighborhood(
    kuzu_conn: kuzu.Connection,
    *,
    max_nodes: int,
    status: str | None,
    domain: str | None,
    confidence: str | None,
    search_query: str | None,
) -> BrainMapResponse:
    nodes: dict[str, BrainMapNode] = {}
    edges: dict[str, BrainMapEdge] = {}

    agent_result = _safe_execute(kuzu_conn, "MATCH (a:Agent) RETURN a LIMIT 1")
    if agent_result is None or not agent_result.has_next():
        return BrainMapResponse()

    agent_raw = dict(agent_result.get_next()[0])
    _add_node(nodes, agent_raw)
    agent_id = str(agent_raw.get("id", ""))

    where_parts = ["true"]
    params: dict[str, Any] = {"agent_id": agent_id, "cap": max_nodes}
    if status:
        where_parts.append("t.status = $status")
        params["status"] = status
    if domain:
        where_parts.append("t.domain = $domain")
        params["domain"] = domain
    where_sql = " AND ".join(where_parts)

    task_result = _safe_execute(
        kuzu_conn,
        f"""
        MATCH (a:Agent {{id: $agent_id}})-[e:AGENT_COMPLETED_TASK]->(t:Task)
        WHERE {where_sql}
        RETURN t, e
        LIMIT $cap
        """,
        params,
    )
    if task_result is None:
        return BrainMapResponse(nodes=list(nodes.values()), edges=[])

    task_ids: list[str] = []
    while task_result.has_next():
        if len(nodes) >= max_nodes:
            break
        task_raw, rel_raw = task_result.get_next()
        task_dict = dict(task_raw)
        _add_node(nodes, task_dict)
        tid = str(task_dict.get("id", ""))
        if tid:
            task_ids.append(tid)
            rel_dict = dict(rel_raw) if isinstance(rel_raw, dict) else {}
            src, dst = _edge_endpoints(rel_dict, agent_id, tid)
            _add_edge(edges, source=src, target=dst, rel_type="AGENT_COMPLETED_TASK", rel_raw=rel_dict)

    for tid in task_ids:
        if len(nodes) >= max_nodes:
            break
        neighbor_result = _safe_execute(
            kuzu_conn,
            """
            MATCH (t:Task {id: $tid})-[e]-(n)
            RETURN n, e
            LIMIT $cap
            """,
            {"tid": tid, "cap": max(1, max_nodes - len(nodes))},
        )
        if neighbor_result is None:
            continue
        while neighbor_result.has_next():
            if len(nodes) >= max_nodes:
                break
            n_raw, e_raw = neighbor_result.get_next()
            n_dict = dict(n_raw)
            _add_node(nodes, n_dict)
            nid = str(n_dict.get("id", ""))
            rel_dict = dict(e_raw) if isinstance(e_raw, dict) else {}
            rel_type = str(rel_dict.get("_label", "LINKED"))
            src, dst = _edge_endpoints(rel_dict, tid, nid)
            _add_edge(edges, source=src, target=dst, rel_type=rel_type, rel_raw=rel_dict)

    filtered_nodes = list(nodes.values())
    if confidence:
        filtered_nodes = [n for n in filtered_nodes if _matches_confidence(n, confidence)]
    if search_query:
        needle = search_query.strip().lower()
        if needle:
            filtered_nodes = [n for n in filtered_nodes if _matches_search(n, needle)]

    keep_ids = {n.id for n in filtered_nodes}
    filtered_edges = [e for e in edges.values() if e.source in keep_ids and e.target in keep_ids]

    return BrainMapResponse(nodes=filtered_nodes[:max_nodes], edges=filtered_edges)


def _fetch_skill_graph(
    kuzu_conn: kuzu.Connection,
    *,
    max_nodes: int,
    node_tables: set[str],
    search_query: str | None,
) -> BrainMapResponse:
    if "Skill" not in node_tables:
        return BrainMapResponse()

    nodes: dict[str, BrainMapNode] = {}
    edges: dict[str, BrainMapEdge] = {}

    agent_result = _safe_execute(kuzu_conn, "MATCH (a:Agent) RETURN a LIMIT 1")
    if agent_result is None or not agent_result.has_next():
        return BrainMapResponse()

    agent_raw = dict(agent_result.get_next()[0])
    agent_id = str(agent_raw.get("id", ""))

    skill_result = _safe_execute(
        kuzu_conn,
        """
        MATCH (a:Agent {id: $agent_id})-[e]-(s:Skill)
        RETURN s, e
        LIMIT $cap
        """,
        {"agent_id": agent_id, "cap": max_nodes},
    )
    if skill_result is None or not skill_result.has_next():
        return BrainMapResponse()

    _add_node(nodes, agent_raw)

    while skill_result.has_next():
        if len(nodes) >= max_nodes:
            break
        s_raw, e_raw = skill_result.get_next()
        s_dict = dict(s_raw)
        _add_node(nodes, s_dict)
        sid = str(s_dict.get("id", ""))
        rel_dict = dict(e_raw) if isinstance(e_raw, dict) else {}
        rel_type = str(rel_dict.get("_label", "LINKED"))
        src, dst = _edge_endpoints(rel_dict, agent_id, sid)
        _add_edge(edges, source=src, target=dst, rel_type=rel_type, rel_raw=rel_dict)

    filtered_nodes = list(nodes.values())
    if search_query:
        needle = search_query.strip().lower()
        if needle:
            filtered_nodes = [n for n in filtered_nodes if _matches_search(n, needle)]

    keep_ids = {n.id for n in filtered_nodes}
    filtered_edges = [e for e in edges.values() if e.source in keep_ids and e.target in keep_ids]
    return BrainMapResponse(nodes=filtered_nodes[:max_nodes], edges=filtered_edges)


@router.get("", response_model=BrainMapResponse)
def get_brain_map(
    request: Request,
    view: str = Query(default="task-neighborhood"),
    max_nodes: int = Query(default=DEFAULT_MAX_NODES, ge=1, le=MAX_MAX_NODES),
    status: str | None = Query(default=None),
    domain: str | None = Query(default=None),
    confidence: str | None = Query(default=None),
    search_query: str | None = Query(default=None),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> BrainMapResponse:
    if view in STUB_VIEWS or view not in ALL_VIEWS:
        return BrainMapResponse()

    cap = min(max_nodes, MAX_MAX_NODES)
    tables = _node_tables(request)

    try:
        if view == "task-neighborhood":
            return _fetch_task_neighborhood(
                kuzu_conn,
                max_nodes=cap,
                status=status,
                domain=domain,
                confidence=confidence,
                search_query=search_query,
            )
        if view == "skill-graph":
            return _fetch_skill_graph(
                kuzu_conn,
                max_nodes=cap,
                node_tables=tables,
                search_query=search_query,
            )
    except RuntimeError:
        return BrainMapResponse()

    return BrainMapResponse()
