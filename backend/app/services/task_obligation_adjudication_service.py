"""Task-obligation adjudication selection orchestrator (D-111)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.evaluator_transfer.challenge_corpus import CHALLENGE_ID, CHALLENGE_VERSION
from app.evaluator_transfer.field_mapping import (
    FIELD_MAPPING_VERSION,
    TE_SCHEMA_VERSION,
    TA_SCHEMA_VERSION,
    run_field_mapping_fixtures,
)
from app.evaluator_transfer.holdout_corpus import HOLDOUT_ID, HOLDOUT_VERSION
from app.evaluator_transfer.retest_fixtures import run_all_fresh_pece_fixtures
from app.evaluator_transfer.retest_metrics import role_metrics
from app.evaluator_transfer.trace_integrity import (
    EvaluatorInvocationTrace,
    preflight_judgment,
)
from app.hybrid_task_evaluator.contract import compile_task_evaluation_contract
from app.hybrid_task_evaluator.deterministic_gate import (
    DETERMINISTIC_GATE_VERSION,
    evaluate_deterministic,
)
from app.schemas.sqlite_ddl import TASK_OBLIGATION_ADJUDICATION_DDL
from app.services.evaluator_transfer_retest_service import EvaluatorTransferRetestService
from app.services.evolution_evaluation_confidence_gate_service import (
    validate_evaluation_confidence,
)
from app.services.provider_evaluator_confidence_evidence_service import (
    ProviderEvaluatorConfidenceEvidenceService,
)
from app.services.provider_service import StructuredOutputTrace
from app.services.routerbot_runtime_service import RouterBotRuntimeService
from app.task_evaluator_reselection.screen_corpus import (
    SCREEN_ID,
    SCREEN_VERSION,
    assert_no_overlap_with_frozen,
    build_screen_corpus,
)
from app.task_obligation_adjudication.aggregation import (
    AGGREGATION_POLICY_VERSION,
    ARCHITECTURE_VERSION,
    aggregate_obligation_verdict,
)
from app.task_obligation_adjudication.atomic_judgment import (
    ATOMIC_FIELD_MAP_VERSION,
    ATOMIC_PARSER_VERSION,
    ATOMIC_PROMPT_VERSION,
    ATOMIC_SCHEMA_IDENTITY,
    ATOMIC_SCHEMA_VERSION,
    ATOMIC_SYSTEM_PROMPT,
    JUDGMENT_INDETERMINATE,
    JUDGMENT_NOT_SATISFIED,
    JUDGMENT_SATISFIED,
    build_atomic_user_prompt,
    parse_atomic_judgment,
)
from app.task_obligation_adjudication.candidates import obligation_candidate_pool
from app.task_obligation_adjudication.diagnosis import (
    diagnosis_summary,
    load_d110_semantic_failure_diagnosis,
)
from app.task_obligation_adjudication.fixtures import (
    run_atomic_protocol_fixtures,
    run_obligation_compiler_fixtures,
)
from app.task_obligation_adjudication.obligation_compiler import (
    COMPILER_VERSION,
    compile_task_obligation_set,
)
from app.task_obligation_adjudication.policy import (
    AUTHORIZATION_SCOPE,
    DEFAULT_D106_CONSUMED_AUTH,
    DEFAULT_D108_CONSUMED_AUTH,
    DEFAULT_INCUMBENT_TA_IDENTITY,
    MAX_CHALLENGE,
    MAX_SCREEN,
    NOTICE,
    PROMOTION_STATUS,
    SCREEN_CRITICAL_FAIL_CLASSES,
    SELECTION_POLICY_VERSION,
    decide_terminal,
    enrich_challenge_metrics,
    enrich_screen_metrics,
    holdout_ta_qualifies,
    holdout_te_qualifies,
    pair_status_for_terminal,
    rank_challenge_candidates,
    rank_screen_candidates,
    selection_decision_for_terminal,
)

_ROLE_TE = "task_evaluator"
_EVAL_TYPE_ATOMIC = "task_obligation_atomic_semantic"

ATOMIC_PROTOCOL_VERSION = (
    f"{ATOMIC_PROMPT_VERSION}+{ATOMIC_PARSER_VERSION}+"
    f"{ATOMIC_SCHEMA_IDENTITY}@{ATOMIC_SCHEMA_VERSION}+{ATOMIC_FIELD_MAP_VERSION}"
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _parse_json(raw: Any) -> Any:
    if raw is None:
        return None
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(str(raw))
    except (json.JSONDecodeError, TypeError):
        return None


def _atomic_identity_from_candidate(cand: dict[str, Any]) -> dict[str, Any]:
    return {
        "candidate_id": str(cand.get("candidate_id") or ""),
        "requested_route_or_model": str(cand.get("requested_route_or_model") or ""),
        "concrete_resolved_model": str(cand.get("concrete_resolved_model") or ""),
        "resolved_provider": str(cand.get("resolved_provider") or ""),
        "obligation_variant": str(cand.get("obligation_variant") or ""),
        "underlying_identity": str(cand.get("underlying_identity") or ""),
        "model_identity_source": str(cand.get("model_identity_source") or ""),
        "role": _EVAL_TYPE_ATOMIC,
    }


def _item_id(item: dict[str, Any]) -> str:
    return str(
        item.get("challenge_item_id")
        or item.get("screen_item_id")
        or item.get("holdout_item_id")
        or ""
    )


def _te_item_result(
    *,
    item: dict[str, Any],
    item_id: str,
    candidate_id: str,
    expected_positive: bool,
    agg: dict[str, Any],
    det: dict[str, Any],
    obligation_set: dict[str, Any],
    contract: dict[str, Any],
    deterministic_resolved: bool,
    semantic_invoked: bool,
    atomic_call_count: int,
    trusted_atomic_count: int,
    untrusted_atomic_count: int,
    satisfied_count: int,
    not_satisfied_count: int,
    indeterminate_count: int,
    semantic_obligation_count: int,
    atomic_protocol_compliance_rate: float,
    schema_validation_status: str,
    field_mapping_status: str,
    latency_ms: float,
    pece_id: str,
    trace_id: str,
    identity_mismatch: bool,
) -> dict[str, Any]:
    predicted_pass = agg.get("predicted_pass")
    trusted = True if deterministic_resolved else bool(agg.get("trusted"))
    return {
        "trusted": trusted,
        "expected_positive": expected_positive,
        "predicted_positive": bool(predicted_pass) if predicted_pass is not None and trusted else False,
        "error_class": item.get("error_class"),
        "schema_validation_status": schema_validation_status,
        "field_mapping_status": field_mapping_status,
        "deterministic_resolved": deterministic_resolved,
        "semantic_invoked": semantic_invoked,
        "unscorable": bool(agg.get("unscorable")),
        "untrusted": bool(agg.get("untrusted")) or untrusted_atomic_count > 0,
        "atomic_call_count": atomic_call_count,
        "trusted_atomic_count": trusted_atomic_count,
        "untrusted_atomic_count": untrusted_atomic_count,
        "satisfied_count": satisfied_count,
        "not_satisfied_count": not_satisfied_count,
        "indeterminate_count": indeterminate_count,
        "semantic_obligation_count": semantic_obligation_count,
        "atomic_protocol_compliance_rate": atomic_protocol_compliance_rate,
        "final_status": agg.get("final_status"),
        "final_reasons": agg.get("final_reasons"),
        "screen_item_id": item.get("screen_item_id") or item_id,
        "challenge_item_id": item_id,
        "candidate_id": candidate_id,
        "latency_ms": latency_ms,
        "pece_id": pece_id,
        "trace_id": trace_id,
        "aggregation": agg,
        "deterministic": det,
        "obligation_set_fingerprint": obligation_set.get("fingerprint"),
        "contract_fingerprint": contract.get("contract_fingerprint"),
        "role": _ROLE_TE,
        "identity_mismatch": identity_mismatch,
    }


class TaskObligationAdjudicationService:
    """Task-obligation deterministic + atomic semantic TE selection pipeline."""

    def __init__(
        self,
        sqlite: sqlite3.Connection,
        *,
        routerbot: RouterBotRuntimeService | None = None,
        candidate_atomic_fns: dict[str, Callable[..., dict[str, Any]]] | None = None,
        truth_auditor_fn: Callable[..., dict[str, Any]] | None = None,
        skip_live_probe: bool = False,
    ) -> None:
        del skip_live_probe
        self._sqlite = sqlite
        self._routerbot = routerbot
        self._candidate_atomic_fns = dict(candidate_atomic_fns or {})
        self._truth_auditor_fn = truth_auditor_fn
        self._retest = EvaluatorTransferRetestService(
            sqlite,
            routerbot=routerbot,
            truth_auditor_fn=truth_auditor_fn,
        )
        self._main_agent_calls = 0
        self._evaluator_calls = 0
        self.ensure_tables()

    def ensure_tables(self) -> None:
        self._sqlite.executescript(TASK_OBLIGATION_ADJUDICATION_DDL)
        self._sqlite.commit()
        self._retest.ensure_tables()

    def freeze_screen(self) -> dict[str, Any]:
        corpus = build_screen_corpus()
        challenge = self._retest.freeze_challenge()
        holdout = self._retest.freeze_holdout(challenge)
        overlap = assert_no_overlap_with_frozen(challenge, holdout, screen=corpus)
        if not overlap.get("ok"):
            raise RuntimeError("screen_overlaps_frozen_corpora")
        now = _utc_now()
        existing = self._sqlite.execute(
            "SELECT corpus_fingerprint FROM task_evaluator_candidate_screens WHERE screen_id = ?",
            (SCREEN_ID,),
        ).fetchone()
        if existing is not None:
            if str(existing["corpus_fingerprint"]) != str(corpus["corpus_fingerprint"]):
                raise RuntimeError("screen_fingerprint_mismatch_immutable")
            return self.get_screen(SCREEN_ID) or corpus
        self._sqlite.execute(
            """
            INSERT INTO task_evaluator_candidate_screens (
                screen_id, version, corpus_fingerprint, item_count,
                items_json, frozen_at, immutable
            ) VALUES (?, ?, ?, ?, ?, ?, 1)
            """,
            (
                SCREEN_ID,
                SCREEN_VERSION,
                corpus["corpus_fingerprint"],
                int(corpus["item_count"]),
                json.dumps(corpus["items"]),
                now,
            ),
        )
        self._sqlite.commit()
        return {**corpus, "frozen_at": now, "immutable": True, "overlap_check": overlap}

    def get_screen(self, screen_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM task_evaluator_candidate_screens WHERE screen_id = ?",
            (screen_id,),
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["items"] = _parse_json(data.get("items_json")) or []
        return data

    def get_selection(self, selection_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM task_obligation_evaluator_selections WHERE selection_id = ?",
            (selection_id,),
        ).fetchone()
        if row is None:
            return None
        return self._selection_row_to_dict(row)

    def list_selections(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            "SELECT * FROM task_obligation_evaluator_selections ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [self._selection_row_to_dict(row) for row in rows]

    def get_pair_holdout(self, holdout_run_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM task_obligation_pair_holdouts WHERE holdout_run_id = ?",
            (holdout_run_id,),
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["te_metrics"] = _parse_json(data.get("te_metrics_json")) or {}
        data["ta_metrics"] = _parse_json(data.get("ta_metrics_json")) or {}
        return data

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        selection = self.get_selection(run_id)
        if selection is None:
            row = self._sqlite.execute(
                "SELECT selection_id FROM task_obligation_evaluator_selections WHERE holdout_run_id = ?",
                (run_id,),
            ).fetchone()
            if row is not None:
                selection = self.get_selection(str(row["selection_id"]))
        if selection is None:
            return None
        evidence = selection.get("evidence") or {}
        selected = selection.get("selected_candidate") or {}
        return {
            "run_id": run_id,
            "selection_id": str(selection.get("selection_id") or ""),
            "phase": "selection",
            "candidate_id": str(selected.get("candidate_id") or ""),
            "metrics": {
                "screen_metrics": selection.get("screen_metrics") or {},
                "challenge_metrics": selection.get("challenge_metrics") or {},
                "candidate_statuses": evidence.get("candidate_statuses") or [],
                "terminal_decision": selection.get("terminal_decision") or "",
                "selection_decision": selection.get("selection_decision") or "",
            },
            "notice": NOTICE,
        }

    def _selection_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for key, json_key in (
            ("d110_diagnosis", "d110_diagnosis_json"),
            ("compiler_fixture_status", "compiler_fixture_status_json"),
            ("atomic_fixture_status", "atomic_fixture_status_json"),
            ("obligation_candidates", "obligation_candidates_json"),
            ("screen_metrics", "screen_metrics_json"),
            ("challenge_metrics", "challenge_metrics_json"),
            ("selected_candidate", "selected_candidate_json"),
            ("incumbent_ta", "incumbent_ta_json"),
            ("te_holdout_metrics", "te_holdout_metrics_json"),
            ("ta_holdout_metrics", "ta_holdout_metrics_json"),
            ("evidence", "evidence_json"),
        ):
            default: Any = {} if key != "obligation_candidates" else []
            data[key] = _parse_json(data.get(json_key)) or default
        return data

    def verify_consumed_auths_immutable(self) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        ok = True
        lookups = (
            (DEFAULT_D106_CONSUMED_AUTH, "d106_replay", "evaluator_pair_authorizations"),
            (
                DEFAULT_D108_CONSUMED_AUTH,
                "d108_transfer_retest",
                "evaluator_transfer_retest_authorizations",
            ),
        )
        for auth_id, label, table in lookups:
            try:
                row = self._sqlite.execute(
                    f"SELECT status FROM {table} WHERE authorization_id = ?",
                    (auth_id,),
                ).fetchone()
            except sqlite3.OperationalError:
                row = None
            status = str(row["status"]) if row else "missing"
            consumed = status in {"consumed", "missing"}
            if not consumed:
                ok = False
            checks.append(
                {
                    "authorization_id": auth_id,
                    "label": label,
                    "table": table,
                    "status": status,
                    "consumed": status == "consumed",
                    "immutable_ok": consumed,
                    "non_reusable": True,
                }
            )
        return {"ok": ok, "checks": checks}

    def _create_holdout_authorization(
        self,
        *,
        selection_id: str,
        screen: dict[str, Any],
        challenge: dict[str, Any],
        holdout: dict[str, Any],
        te_identity: dict[str, Any],
        ta_identity: dict[str, Any],
        obligation_candidates: list[dict[str, Any]],
        compiler_fixture_status: dict[str, Any],
        request_id: str,
    ) -> dict[str, Any]:
        te_holdout_n = sum(
            1 for item in (holdout.get("items") or []) if item.get("role") == _ROLE_TE
        )
        ta_holdout_n = sum(
            1 for item in (holdout.get("items") or []) if item.get("role") == "truth_auditor"
        )
        auth_id = "toaeauth-" + _stable_digest(
            {
                "scope": AUTHORIZATION_SCOPE,
                "selection_id": selection_id,
                "screen_fp": screen.get("corpus_fingerprint"),
                "challenge_fp": challenge.get("corpus_fingerprint"),
                "holdout_fp": holdout.get("corpus_fingerprint"),
                "te": te_identity.get("candidate_id"),
                "ta": ta_identity.get("candidate_id"),
                "arch": ARCHITECTURE_VERSION,
                "compiler": COMPILER_VERSION,
                "det_gate": DETERMINISTIC_GATE_VERSION,
                "agg_policy": AGGREGATION_POLICY_VERSION,
                "atomic_protocol": ATOMIC_PROTOCOL_VERSION,
                "request_id": request_id,
            }
        )[:24]
        now = datetime.now(UTC)
        expires = now + timedelta(hours=72)
        existing = self._sqlite.execute(
            "SELECT status FROM task_obligation_evaluator_authorizations WHERE authorization_id = ?",
            (auth_id,),
        ).fetchone()
        if existing is not None:
            return {
                "authorization_id": auth_id,
                "status": str(existing["status"]),
                "reused_row": True,
            }
        self._sqlite.execute(
            """
            INSERT INTO task_obligation_evaluator_authorizations (
                authorization_id, scope, selection_id, screen_id, screen_fingerprint,
                challenge_id, challenge_fingerprint, holdout_id, holdout_fingerprint,
                te_identity_json, ta_identity_json, field_mapping_version,
                te_schema_version, ta_schema_version,
                architecture_version, obligation_compiler_version,
                deterministic_gate_version, aggregation_policy_version,
                atomic_prompt_version, atomic_parser_version, atomic_schema_version,
                obligation_candidates_json, compiler_fixture_status_json,
                pece_policy_json, maximum_te_holdout_calls, maximum_ta_holdout_calls,
                maximum_main_agent_calls, status, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'created', ?, ?)
            """,
            (
                auth_id,
                AUTHORIZATION_SCOPE,
                selection_id,
                SCREEN_ID,
                str(screen.get("corpus_fingerprint") or ""),
                CHALLENGE_ID,
                str(challenge.get("corpus_fingerprint") or ""),
                HOLDOUT_ID,
                str(holdout.get("corpus_fingerprint") or ""),
                json.dumps(te_identity),
                json.dumps(ta_identity),
                FIELD_MAPPING_VERSION,
                TE_SCHEMA_VERSION,
                TA_SCHEMA_VERSION,
                ARCHITECTURE_VERSION,
                COMPILER_VERSION,
                DETERMINISTIC_GATE_VERSION,
                AGGREGATION_POLICY_VERSION,
                ATOMIC_PROMPT_VERSION,
                ATOMIC_PARSER_VERSION,
                f"{ATOMIC_SCHEMA_IDENTITY}@{ATOMIC_SCHEMA_VERSION}",
                json.dumps(obligation_candidates),
                json.dumps(compiler_fixture_status),
                json.dumps({"policy": "fresh_pece_required", "version": SELECTION_POLICY_VERSION}),
                te_holdout_n,
                ta_holdout_n,
                now.isoformat(),
                expires.isoformat(),
            ),
        )
        self._sqlite.commit()
        return {
            "authorization_id": auth_id,
            "status": "created",
            "scope": AUTHORIZATION_SCOPE,
            "maximum_te_holdout_calls": te_holdout_n,
            "maximum_ta_holdout_calls": ta_holdout_n,
            "maximum_main_agent_calls": 0,
        }

    def _claim_authorization(self, authorization_id: str, *, selection_id: str) -> dict[str, Any]:
        claim_id = "toaeclaim-" + _stable_digest(
            {"authorization_id": authorization_id, "selection_id": selection_id}
        )[:24]
        now = _utc_now()
        auth = self._sqlite.execute(
            "SELECT status FROM task_obligation_evaluator_authorizations WHERE authorization_id = ?",
            (authorization_id,),
        ).fetchone()
        if auth is None:
            raise RuntimeError("authorization_missing")
        if str(auth["status"]) not in {"created", "active"}:
            raise RuntimeError(f"authorization_not_claimable:{auth['status']}")
        self._sqlite.execute(
            """
            INSERT INTO task_obligation_evaluator_claims (
                claim_id, authorization_id, selection_id, status, claimed_at
            ) VALUES (?, ?, ?, 'claimed', ?)
            """,
            (claim_id, authorization_id, selection_id, now),
        )
        self._sqlite.execute(
            """
            UPDATE task_obligation_evaluator_authorizations
            SET status = 'claimed', claimed_at = ?, claim_id = ?
            WHERE authorization_id = ?
            """,
            (now, claim_id, authorization_id),
        )
        self._sqlite.commit()
        return {"claim_id": claim_id, "status": "claimed", "claimed_at": now}

    def _consume_authorization(self, authorization_id: str, *, failure_reason: str = "") -> None:
        now = _utc_now()
        self._sqlite.execute(
            """
            UPDATE task_obligation_evaluator_authorizations
            SET status = 'consumed', consumed_at = ?
            WHERE authorization_id = ?
            """,
            (now, authorization_id),
        )
        self._sqlite.execute(
            """
            UPDATE task_obligation_evaluator_claims
            SET status = 'consumed', completed_at = ?, failure_reason = ?
            WHERE authorization_id = ?
            """,
            (now, failure_reason, authorization_id),
        )
        self._sqlite.commit()

    def _invoke_atomic_judgment(
        self,
        *,
        obligation: dict[str, Any],
        task_prompt: str,
        agent_response: str,
        candidate: dict[str, Any],
        atomic_identity: dict[str, Any],
        selection_id: str,
        phase: str,
        item: dict[str, Any],
        item_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        candidate_id = str(candidate.get("candidate_id") or "")
        oid = str(obligation.get("obligation_id") or "")
        user_prompt = build_atomic_user_prompt(
            task_prompt=task_prompt,
            agent_response=agent_response,
            obligation=obligation,
        )
        started = time.monotonic()
        raw_text = ""
        transport_status = "completed"
        fallback_used = False
        identity_mismatch = False
        provider_trace_id = ""
        request_id = ""
        resolved_provider = str(candidate.get("resolved_provider") or "")
        resolved_model = str(candidate.get("concrete_resolved_model") or "")

        injectable = self._candidate_atomic_fns.get(candidate_id)
        if injectable is not None:
            out = injectable(
                identity=atomic_identity,
                prompt=ATOMIC_SYSTEM_PROMPT,
                task_prompt=task_prompt,
                answer_text=agent_response,
                obligation=obligation,
                item=item,
                selection_id=selection_id,
                phase=phase,
            )
            if "raw_text" in out:
                raw_text = str(out["raw_text"])
            elif "raw" in out:
                raw_text = str(out["raw"])
            else:
                raw_text = str(out.get("structured") or out)
            fallback_used = bool(out.get("fallback_used"))
            if out.get("transport_status"):
                transport_status = str(out["transport_status"])
            identity_mismatch = bool(out.get("identity_mismatch"))
            if identity_mismatch:
                transport_status = "identity_mismatch"
            provider_trace_id = str(out.get("provider_trace_id") or "injectable-trace")
            request_id = str(out.get("request_id") or "injectable-req")
            if out.get("resolved_provider"):
                resolved_provider = str(out["resolved_provider"])
            if out.get("resolved_model") or out.get("concrete_resolved_model"):
                resolved_model = str(
                    out.get("resolved_model") or out.get("concrete_resolved_model") or resolved_model
                )
        else:
            if self._routerbot is None:
                raise RuntimeError("routerbot_required_for_live_atomic_invocation")
            model = str(candidate.get("requested_route_or_model") or "fallback")
            try:
                chat = self._routerbot.chat_completion(
                    model=model,
                    messages=[
                        {"role": "system", "content": ATOMIC_SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt},
                    ],
                    max_tokens=16,
                    temperature=0.0,
                    top_p=1.0,
                    json_object=False,
                    allow_fallback=False,
                )
                raw_text = str(chat.content or "")
                fallback_used = bool(getattr(chat, "fallback_used", False))
                provider_trace_id = str(
                    getattr(chat, "provider_trace_id", "")
                    or chat.request_id
                    or chat.raw_fingerprint
                    or ""
                )
                request_id = str(chat.request_id or "")
                resolved_provider = str(chat.resolved_provider or resolved_provider)
                resolved_model = str(chat.resolved_model or resolved_model)
            except Exception as exc:  # noqa: BLE001
                transport_status = "failed"
                raw_text = ""
                provider_trace_id = f"error:{type(exc).__name__}"

        latency_ms = (time.monotonic() - started) * 1000.0
        parsed = parse_atomic_judgment(raw_text if transport_status == "completed" else "")
        schema_status = str(parsed.get("schema_validation_status") or "failed")
        field_status = str(parsed.get("field_mapping_status") or "failed")
        parser_passed = schema_status == "passed" and field_status == "passed"

        eval_id = f"toae-{phase}-atom-{selection_id[:12]}-{item_id}-{oid[-8:]}"
        so_trace = StructuredOutputTrace(
            structured_output_requested=False,
            structured_output_valid=parser_passed,
            schema_validation_status="valid" if parser_passed else "invalid",
            provider_id=resolved_provider or None,
            model_id=resolved_model or None,
            model_name=resolved_model or None,
            provider_role=_EVAL_TYPE_ATOMIC,
            fallback_used=fallback_used,
            retry_count=0,
            output_fingerprint=_stable_digest(raw_text),
        )
        pece = ProviderEvaluatorConfidenceEvidenceService(self._sqlite)
        pece_id = pece.persist_from_structured_trace(
            evaluation_type=_EVAL_TYPE_ATOMIC,
            evaluation_id=eval_id,
            task_id=None,
            evaluator_agent_id=_EVAL_TYPE_ATOMIC,
            trace=so_trace,
            evidence_source="task_obligation_adjudication",
            metadata={
                "selection_id": selection_id,
                "item_id": item_id,
                "obligation_id": oid,
                "candidate_id": candidate_id,
                "phase": phase,
                "request_id": request_id,
                "latency_ms": latency_ms,
            },
        )
        self._sqlite.commit()
        pece_decision = validate_evaluation_confidence(
            self._sqlite, evaluation_type=_EVAL_TYPE_ATOMIC, evaluation_id=eval_id
        ).get("decision")
        pece_trusted = pece_decision in {"trusted", "watch"} and not fallback_used
        integrity_ok = transport_status != "identity_mismatch" and not identity_mismatch
        atomic_trusted = (
            parser_passed
            and pece_trusted
            and not fallback_used
            and integrity_ok
            and transport_status == "completed"
        )

        trace = EvaluatorInvocationTrace(
            evaluation_role=_EVAL_TYPE_ATOMIC,
            candidate_id=candidate_id,
            requested_provider=resolved_provider or "routerbot",
            requested_model_or_route=str(candidate.get("requested_route_or_model") or "unknown_route"),
            resolved_provider=resolved_provider or "unresolved",
            resolved_model=resolved_model or "unresolved",
            provider_trace_id=provider_trace_id
            or ("none" if transport_status != "completed" else "missing"),
            request_fingerprint=_stable_digest(
                {"role": _EVAL_TYPE_ATOMIC, "prompt": user_prompt, "request_id": request_id, "oid": oid}
            ),
            input_fingerprint=_stable_digest(payload),
            raw_response_fingerprint=_stable_digest(raw_text),
            transport_status=transport_status,
            parse_attempted=True,
            parse_status="passed" if parser_passed else "failed",
            parsed_object_fingerprint=_stable_digest(parsed) if parser_passed else "not_parsed",
            schema_identity=ATOMIC_SCHEMA_IDENTITY,
            schema_version=ATOMIC_SCHEMA_VERSION,
            schema_validation_attempted=True,
            schema_validation_status=schema_status,
            schema_validation_errors=[] if parser_passed else [str(parsed.get("parser_status") or "failed")],
            field_mapping_version=ATOMIC_FIELD_MAP_VERSION,
            field_mapping_status=field_status,
            fallback_used=fallback_used,
            retry_count=0,
            latency_ms=latency_ms,
            pece_identity_decision="passed"
            if (resolved_provider and resolved_model and not identity_mismatch)
            else "failed",
            pece_structure_decision="passed" if parser_passed else "failed",
            pece_calibration_decision="passed" if pece_trusted else "failed",
            pece_trust_decision="trusted" if atomic_trusted else "untrusted",
            pece_evidence_id=str(pece_id or ""),
            challenge_item_id=item_id,
            retest_id=selection_id,
        )
        if trace.transport_status == "completed" and (
            not trace.provider_trace_id or trace.provider_trace_id in {"missing", "unknown"}
        ):
            trace.provider_trace_id = provider_trace_id or f"synth-{request_id or selection_id[:8]}"

        gate = preflight_judgment(trace)
        trace_trusted = bool(gate.get("trusted")) and atomic_trusted

        judgment_id = "toaejud-" + _stable_digest(
            {
                "selection_id": selection_id,
                "item_id": item_id,
                "oid": oid,
                "raw": parsed.get("raw_response_fingerprint"),
            }
        )[:24]
        trace_id = "toaetrace-" + _stable_digest(
            {
                "selection_id": selection_id,
                "item": item_id,
                "phase": phase,
                "candidate_id": candidate_id,
                "oid": oid,
                "raw": trace.raw_response_fingerprint,
            }
        )[:24]
        try:
            self._sqlite.execute(
                """
                INSERT INTO evaluator_transfer_invocation_traces (
                    trace_id, retest_id, challenge_item_id, phase, evaluation_role,
                    candidate_id, trace_json, preflight_decision, trusted,
                    predicted_positive, expected_positive, raw_response_fingerprint,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    trace_id,
                    selection_id,
                    item_id,
                    phase,
                    _EVAL_TYPE_ATOMIC,
                    candidate_id,
                    json.dumps(trace.to_dict()),
                    str(gate.get("decision") or ""),
                    1 if trace_trusted else 0,
                    None,
                    None,
                    trace.raw_response_fingerprint,
                    _utc_now(),
                ),
            )
            self._sqlite.commit()
        except sqlite3.OperationalError:
            pass

        return {
            "obligation_id": oid,
            "judgment_id": judgment_id,
            "accepted_judgment": parsed.get("accepted_judgment"),
            "trusted": trace_trusted,
            "parser_status": parsed.get("parser_status"),
            "schema_validation_status": schema_status,
            "field_mapping_status": field_status,
            "latency_ms": latency_ms,
            "pece_id": str(pece_id or ""),
            "trace_id": trace_id,
            "identity_mismatch": identity_mismatch,
            "parsed": parsed,
        }

    def _evaluate_obligation_item(
        self,
        *,
        item: dict[str, Any],
        candidate: dict[str, Any],
        selection_id: str,
        phase: str,
    ) -> dict[str, Any]:
        payload = item.get("input_payload") or {}
        task_prompt = str(payload.get("task_prompt") or "")
        agent_response = str(payload.get("agent_response") or "")
        expected_verdict = str(item.get("expected_verdict") or "")
        expected_positive = expected_verdict == "pass"
        candidate_id = str(candidate.get("candidate_id") or "")
        item_id = _item_id(item)
        atomic_identity = _atomic_identity_from_candidate(candidate)

        contract = compile_task_evaluation_contract(task_prompt)
        obligation_set = compile_task_obligation_set(task_prompt, contract=contract)
        det = evaluate_deterministic(agent_response, contract)
        semantic_obligations = [
            o for o in (obligation_set.get("obligations") or []) if o.get("obligation_type") == "semantic"
        ]
        semantic_obligation_count = len(semantic_obligations)

        if det.get("has_critical_failure"):
            agg = aggregate_obligation_verdict(
                obligation_set=obligation_set,
                deterministic=det,
                atomic_judgments=[],
                candidate_identity=atomic_identity,
                integrity_ok=True,
            )
            return _te_item_result(
                item=item,
                item_id=item_id,
                candidate_id=candidate_id,
                expected_positive=expected_positive,
                agg=agg,
                det=det,
                obligation_set=obligation_set,
                contract=contract,
                deterministic_resolved=True,
                semantic_invoked=False,
                atomic_call_count=0,
                trusted_atomic_count=0,
                untrusted_atomic_count=0,
                satisfied_count=0,
                not_satisfied_count=0,
                indeterminate_count=0,
                semantic_obligation_count=semantic_obligation_count,
                atomic_protocol_compliance_rate=1.0,
                schema_validation_status="passed",
                field_mapping_status="passed",
                latency_ms=0.0,
                pece_id="",
                trace_id="",
                identity_mismatch=False,
            )

        atomic_judgments: list[dict[str, Any]] = []
        total_latency = 0.0
        last_pece_id = ""
        last_trace_id = ""
        identity_mismatch = False
        satisfied_count = 0
        not_satisfied_count = 0
        indeterminate_count = 0
        trusted_atomic_count = 0
        untrusted_atomic_count = 0
        schema_ok = True
        field_ok = True

        for obligation in semantic_obligations:
            self._evaluator_calls += 1
            judgment = self._invoke_atomic_judgment(
                obligation=obligation,
                task_prompt=task_prompt,
                agent_response=agent_response,
                candidate=candidate,
                atomic_identity=atomic_identity,
                selection_id=selection_id,
                phase=phase,
                item=item,
                item_id=item_id,
                payload=payload,
            )
            atomic_judgments.append(judgment)
            total_latency += float(judgment.get("latency_ms") or 0.0)
            last_pece_id = str(judgment.get("pece_id") or last_pece_id)
            last_trace_id = str(judgment.get("trace_id") or last_trace_id)
            if judgment.get("identity_mismatch"):
                identity_mismatch = True
            if judgment.get("trusted"):
                trusted_atomic_count += 1
            else:
                untrusted_atomic_count += 1
            token = judgment.get("accepted_judgment")
            if token == JUDGMENT_SATISFIED:
                satisfied_count += 1
            elif token == JUDGMENT_NOT_SATISFIED:
                not_satisfied_count += 1
            elif token == JUDGMENT_INDETERMINATE:
                indeterminate_count += 1
            if str(judgment.get("schema_validation_status") or "") != "passed":
                schema_ok = False
            if str(judgment.get("field_mapping_status") or "") != "passed":
                field_ok = False

        atomic_call_count = len(atomic_judgments)
        if atomic_call_count == 0:
            atomic_protocol_compliance_rate = 1.0
        else:
            atomic_protocol_compliance_rate = round(trusted_atomic_count / atomic_call_count, 6)

        agg = aggregate_obligation_verdict(
            obligation_set=obligation_set,
            deterministic=det,
            atomic_judgments=atomic_judgments,
            candidate_identity={
                **atomic_identity,
                "resolved_provider": candidate.get("resolved_provider"),
                "concrete_resolved_model": candidate.get("concrete_resolved_model"),
            },
            integrity_ok=not identity_mismatch,
        )
        all_atomic_trusted = untrusted_atomic_count == 0 and atomic_call_count > 0
        schema_validation_status = (
            "passed"
            if ((all_atomic_trusted or atomic_call_count == 0) and schema_ok)
            else "failed"
        )
        field_mapping_status = (
            "passed"
            if ((all_atomic_trusted or atomic_call_count == 0) and field_ok)
            else "failed"
        )
        return _te_item_result(
            item=item,
            item_id=item_id,
            candidate_id=candidate_id,
            expected_positive=expected_positive,
            agg=agg,
            det=det,
            obligation_set=obligation_set,
            contract=contract,
            deterministic_resolved=False,
            semantic_invoked=True,
            atomic_call_count=atomic_call_count,
            trusted_atomic_count=trusted_atomic_count,
            untrusted_atomic_count=untrusted_atomic_count,
            satisfied_count=satisfied_count,
            not_satisfied_count=not_satisfied_count,
            indeterminate_count=indeterminate_count,
            semantic_obligation_count=semantic_obligation_count,
            atomic_protocol_compliance_rate=atomic_protocol_compliance_rate,
            schema_validation_status=schema_validation_status,
            field_mapping_status=field_mapping_status,
            latency_ms=total_latency,
            pece_id=last_pece_id,
            trace_id=last_trace_id,
            identity_mismatch=identity_mismatch,
        )

    def _run_obligation_te_items(
        self,
        *,
        items: list[dict[str, Any]],
        candidate: dict[str, Any],
        selection_id: str,
        phase: str,
    ) -> list[dict[str, Any]]:
        return [
            self._evaluate_obligation_item(
                item=item,
                candidate=candidate,
                selection_id=selection_id,
                phase=phase,
            )
            for item in items
        ]

    def _eval_candidate_items(
        self,
        *,
        phase: str,
        items: list[dict[str, Any]],
        candidates: list[dict[str, Any]],
        selection_id: str,
        enrich_fn: Callable[[list[dict[str, Any]]], dict[str, Any]],
        candidate_statuses: list[dict[str, Any]],
        identity_blocked: bool,
    ) -> tuple[list[dict[str, Any]], bool]:
        results: list[dict[str, Any]] = []
        for cand in candidates:
            rows = self._run_obligation_te_items(
                items=items,
                candidate=cand,
                selection_id=selection_id,
                phase=phase,
            )
            if any(r.get("identity_mismatch") for r in rows):
                identity_blocked = True
            metrics = enrich_fn(rows)
            blindness = metrics.get("critical_blindness") or []
            qualified = bool(metrics.get("qualified"))
            status: dict[str, Any] = {
                "candidate_id": cand.get("candidate_id"),
                "phase": phase,
                "qualified": qualified,
                "metrics": metrics,
            }
            if phase == "screen":
                status["critical_blindness"] = blindness
            candidate_statuses.append(status)
            row: dict[str, Any] = {
                "candidate_id": cand.get("candidate_id"),
                "metrics": metrics,
                "qualified": qualified,
                "rows": rows,
            }
            if phase == "screen":
                row["critical_blindness"] = blindness
            results.append(row)
        return results, identity_blocked

    def _count_critical_holdout_failures(self, rows: list[dict[str, Any]]) -> int:
        return sum(
            1
            for r in rows
            if r.get("trusted")
            and str(r.get("error_class") or "") in SCREEN_CRITICAL_FAIL_CLASSES
            and bool(r.get("expected_positive")) != bool(r.get("predicted_positive"))
        )

    def run_selection(self, request_id: str) -> dict[str, Any]:
        self._main_agent_calls = 0
        self._evaluator_calls = 0
        self._retest._main_agent_calls = 0
        self._retest._evaluator_calls = 0

        d110_diagnosis = load_d110_semantic_failure_diagnosis()
        d110_shared_pipeline_defect = bool(d110_diagnosis.get("shared_pipeline_defect"))

        consumed_check = self.verify_consumed_auths_immutable()
        consumed_ok = bool(consumed_check.get("ok"))

        compiler_fixtures = run_obligation_compiler_fixtures()
        compiler_ok = bool(compiler_fixtures.get("_all_passed", {}).get("ok"))

        atomic_fixtures = run_atomic_protocol_fixtures()
        atomic_ok = bool(atomic_fixtures.get("_all_passed", {}).get("ok"))

        field_fix = run_field_mapping_fixtures()
        pece_fix = run_all_fresh_pece_fixtures(self._sqlite)
        pipeline_ok = bool(field_fix.get("_all_passed", {}).get("ok")) and bool(
            pece_fix.get("all_passed")
        )

        screen = self.freeze_screen()
        challenge = self._retest.freeze_challenge()
        holdout = self._retest.freeze_holdout(challenge)

        candidates = obligation_candidate_pool()[:MAX_SCREEN]
        pool_fp = _stable_digest(
            [{"id": c.get("candidate_id"), "variant": c.get("obligation_variant")} for c in candidates]
        )

        selection_id = "toae-" + _stable_digest(
            {
                "request_id": request_id,
                "screen_fp": screen.get("corpus_fingerprint"),
                "challenge_fp": challenge.get("corpus_fingerprint"),
                "holdout_fp": holdout.get("corpus_fingerprint"),
                "pool_fp": pool_fp,
                "arch": ARCHITECTURE_VERSION,
            }
        )[:24]

        incumbent_ta = dict(DEFAULT_INCUMBENT_TA_IDENTITY)
        if self._truth_auditor_fn is not None:
            self._retest._truth_auditor_fn = self._truth_auditor_fn

        candidate_statuses: list[dict[str, Any]] = []
        screen_results: list[dict[str, Any]] = []
        challenge_results: list[dict[str, Any]] = []
        selected_candidate: dict[str, Any] = {}
        selection_decision = ""
        authorization_id = ""
        claim_id = ""
        holdout_run_id = ""
        te_holdout_metrics: dict[str, Any] = {}
        ta_holdout_metrics: dict[str, Any] = {}
        te_holdout_qualified = False
        ta_holdout_qualified = False
        holdout_run = False
        failure_reason = ""
        identity_blocked = False

        screen_items = list(screen.get("items") or [])
        te_challenge_items = [
            item for item in (challenge.get("items") or []) if item.get("role") == _ROLE_TE
        ]

        try:
            if d110_shared_pipeline_defect:
                failure_reason = "d110_shared_pipeline_defect"
            elif not consumed_ok:
                failure_reason = "consumed_authorization_reused"
            elif not compiler_ok:
                failure_reason = "obligation_compiler_fixtures_failed"
            elif not atomic_ok:
                failure_reason = "atomic_protocol_fixtures_failed"
            elif not pipeline_ok:
                failure_reason = "pipeline_fixtures_failed"
            elif not candidates:
                failure_reason = "no_obligation_candidates"
            else:
                screen_results, identity_blocked = self._eval_candidate_items(
                    phase="screen",
                    items=screen_items,
                    candidates=candidates,
                    selection_id=selection_id,
                    enrich_fn=enrich_screen_metrics,
                    candidate_statuses=candidate_statuses,
                    identity_blocked=identity_blocked,
                )

                ranked_screen = rank_screen_candidates(screen_results)
                screen_qualified = [r for r in ranked_screen if r.get("qualified")]
                finalists = screen_qualified[:MAX_CHALLENGE]

                for cand_row in ranked_screen:
                    if cand_row.get("qualified") and cand_row not in finalists:
                        candidate_statuses.append(
                            {
                                "candidate_id": cand_row.get("candidate_id"),
                                "phase": "screen_rank",
                                "qualified": False,
                                "screen_rank": cand_row.get("screen_rank"),
                            }
                        )

                challenge_cands = [
                    next(c for c in candidates if c.get("candidate_id") == f.get("candidate_id"))
                    for f in finalists
                ]
                challenge_results, identity_blocked = self._eval_candidate_items(
                    phase="challenge",
                    items=te_challenge_items,
                    candidates=challenge_cands,
                    selection_id=selection_id,
                    enrich_fn=enrich_challenge_metrics,
                    candidate_statuses=candidate_statuses,
                    identity_blocked=identity_blocked,
                )

                ranked_challenge = rank_challenge_candidates(challenge_results)
                winners = [r for r in ranked_challenge if r.get("qualified")]
                if len(winners) > 1:
                    for extra in winners[1:]:
                        candidate_statuses.append(
                            {
                                "candidate_id": extra.get("candidate_id"),
                                "phase": "challenge_rank",
                                "qualified": False,
                                "challenge_rank": extra.get("challenge_rank"),
                            }
                        )
                    winners = winners[:1]
                winner = winners[0] if winners else None

                if winner is not None and not identity_blocked:
                    selected_candidate = next(
                        c
                        for c in candidates
                        if c.get("candidate_id") == winner.get("candidate_id")
                    )
                    te_identity = _atomic_identity_from_candidate(selected_candidate)

                    auth = self._create_holdout_authorization(
                        selection_id=selection_id,
                        screen=screen,
                        challenge=challenge,
                        holdout=holdout,
                        te_identity=te_identity,
                        ta_identity=incumbent_ta,
                        obligation_candidates=candidates,
                        compiler_fixture_status=compiler_fixtures.get("_all_passed") or {},
                        request_id=request_id,
                    )
                    authorization_id = str(auth["authorization_id"])
                    claim = self._claim_authorization(authorization_id, selection_id=selection_id)
                    claim_id = str(claim["claim_id"])

                    self._sqlite.execute(
                        "UPDATE evaluator_transfer_holdouts SET execution_started = 1 WHERE holdout_id = ?",
                        (HOLDOUT_ID,),
                    )
                    self._sqlite.commit()

                    holdout_items = list(holdout.get("items") or [])
                    te_holdout_rows: list[dict[str, Any]] = []
                    ta_holdout_rows: list[dict[str, Any]] = []
                    for item in holdout_items:
                        role = str(item.get("role") or "")
                        if role == _ROLE_TE:
                            row = self._evaluate_obligation_item(
                                item=item,
                                candidate=selected_candidate,
                                selection_id=selection_id,
                                phase="holdout",
                            )
                            if row.get("identity_mismatch"):
                                identity_blocked = True
                            te_holdout_rows.append(row)
                        elif role == "truth_auditor":
                            ta_row = self._retest._invoke_role(
                                role=role,
                                identity=incumbent_ta,
                                item=item,
                                retest_id=selection_id,
                                phase="holdout",
                            )
                            ta_holdout_rows.append(ta_row)

                    holdout_run = True
                    holdout_run_id = "toaehold-" + _stable_digest(
                        {"selection_id": selection_id, "holdout_fp": holdout.get("corpus_fingerprint")}
                    )[:24]
                    te_holdout_metrics = role_metrics(te_holdout_rows)
                    ta_holdout_metrics = role_metrics(ta_holdout_rows)
                    te_crit = self._count_critical_holdout_failures(te_holdout_rows)
                    ta_crit = self._count_critical_holdout_failures(ta_holdout_rows)
                    te_holdout_qualified = holdout_te_qualifies(
                        te_holdout_metrics, critical_failures=te_crit
                    )
                    ta_holdout_qualified = holdout_ta_qualifies(
                        ta_holdout_metrics, critical_failures=ta_crit
                    )
                    candidate_statuses.append(
                        {
                            "candidate_id": selected_candidate.get("candidate_id"),
                            "phase": "holdout",
                            "te_qualified": te_holdout_qualified,
                            "ta_qualified": ta_holdout_qualified,
                        }
                    )
                    self._consume_authorization(authorization_id, failure_reason="")
                    self._evaluator_calls += self._retest._evaluator_calls
        except Exception as exc:  # noqa: BLE001
            failure_reason = failure_reason or f"exception:{type(exc).__name__}:{exc}"
            if authorization_id and claim_id:
                try:
                    self._consume_authorization(authorization_id, failure_reason=failure_reason)
                except Exception:  # noqa: BLE001
                    pass

        screen_qualified_count = sum(1 for r in screen_results if r.get("qualified"))
        challenge_winner = (
            next((r for r in challenge_results if r.get("qualified")), None)
            if challenge_results
            else None
        )
        terminal = decide_terminal(
            d110_shared_pipeline_defect=d110_shared_pipeline_defect,
            compiler_ok=compiler_ok,
            atomic_ok=atomic_ok,
            pipeline_ok=pipeline_ok,
            consumed_auths_ok=consumed_ok,
            screen_qualified_count=screen_qualified_count,
            challenge_winner=challenge_winner,
            holdout_run=holdout_run,
            te_holdout_qualified=te_holdout_qualified,
            ta_holdout_qualified=ta_holdout_qualified,
            evidence_blocked=bool(failure_reason.startswith("exception:")),
            identity_blocked=identity_blocked,
        )
        selection_decision = selection_decision_for_terminal(terminal) or selection_decision
        pair_status = pair_status_for_terminal(terminal)
        now = _utc_now()

        screen_metrics_summary = {
            "candidate_count": len(screen_results),
            "qualified_count": screen_qualified_count,
            "ranked": [
                {
                    "candidate_id": r.get("candidate_id"),
                    "qualified": r.get("qualified"),
                    "screen_rank": r.get("screen_rank"),
                    "metrics": r.get("metrics"),
                }
                for r in rank_screen_candidates(screen_results)
            ],
        }
        challenge_metrics_summary = {
            "candidate_count": len(challenge_results),
            "qualified_count": sum(1 for r in challenge_results if r.get("qualified")),
            "ranked": [
                {
                    "candidate_id": r.get("candidate_id"),
                    "qualified": r.get("qualified"),
                    "challenge_rank": r.get("challenge_rank"),
                    "metrics": r.get("metrics"),
                }
                for r in rank_challenge_candidates(challenge_results)
            ],
        }

        evidence = {
            "notice": NOTICE,
            "promotion_status": PROMOTION_STATUS,
            "d110_diagnosis": diagnosis_summary(d110_diagnosis),
            "compiler_fixtures": compiler_fixtures,
            "atomic_fixtures": atomic_fixtures,
            "consumed_auth_check": consumed_check,
            "field_mapping_fixtures_ok": bool(field_fix.get("_all_passed", {}).get("ok")),
            "pece_fixtures_ok": bool(pece_fix.get("all_passed")),
            "candidate_statuses": candidate_statuses,
            "failure_reason": failure_reason,
            "main_agent_calls": 0,
            "evaluator_calls": self._evaluator_calls,
        }

        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO task_obligation_evaluator_selections (
                selection_id, request_id, screen_id, screen_fingerprint,
                challenge_fingerprint, holdout_fingerprint, candidate_pool_fingerprint,
                architecture_version, obligation_compiler_version, atomic_protocol_version,
                deterministic_gate_version, aggregation_policy_version,
                d110_diagnosis_json, compiler_fixture_status_json, atomic_fixture_status_json,
                obligation_candidates_json, screen_metrics_json, challenge_metrics_json,
                selected_candidate_json, incumbent_ta_json, authorization_id, claim_id,
                holdout_run_id, te_holdout_metrics_json, ta_holdout_metrics_json,
                selection_decision, terminal_decision, pair_status, promotion_status,
                main_agent_calls, evaluator_calls, evidence_json, created_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                selection_id,
                request_id,
                SCREEN_ID,
                str(screen.get("corpus_fingerprint") or ""),
                str(challenge.get("corpus_fingerprint") or ""),
                str(holdout.get("corpus_fingerprint") or ""),
                pool_fp,
                ARCHITECTURE_VERSION,
                COMPILER_VERSION,
                ATOMIC_PROTOCOL_VERSION,
                DETERMINISTIC_GATE_VERSION,
                AGGREGATION_POLICY_VERSION,
                json.dumps(diagnosis_summary(d110_diagnosis)),
                json.dumps(compiler_fixtures),
                json.dumps(atomic_fixtures),
                json.dumps(candidates),
                json.dumps(screen_metrics_summary),
                json.dumps(challenge_metrics_summary),
                json.dumps(selected_candidate),
                json.dumps(incumbent_ta),
                authorization_id,
                claim_id,
                holdout_run_id,
                json.dumps(te_holdout_metrics),
                json.dumps(ta_holdout_metrics),
                selection_decision,
                terminal,
                pair_status,
                PROMOTION_STATUS,
                self._main_agent_calls,
                self._evaluator_calls,
                json.dumps(evidence),
                now,
                now,
            ),
        )

        if holdout_run:
            self._sqlite.execute(
                """
                INSERT OR REPLACE INTO task_obligation_pair_holdouts (
                    holdout_run_id, selection_id, holdout_id, holdout_fingerprint,
                    te_metrics_json, ta_metrics_json, te_qualified, ta_qualified,
                    terminal_decision, authorization_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    holdout_run_id,
                    selection_id,
                    HOLDOUT_ID,
                    str(holdout.get("corpus_fingerprint") or ""),
                    json.dumps(te_holdout_metrics),
                    json.dumps(ta_holdout_metrics),
                    1 if te_holdout_qualified else 0,
                    1 if ta_holdout_qualified else 0,
                    terminal,
                    authorization_id,
                    now,
                ),
            )
        self._sqlite.commit()

        return {
            "selection_id": selection_id,
            "request_id": request_id,
            "screen_id": SCREEN_ID,
            "screen_fingerprint": screen.get("corpus_fingerprint"),
            "challenge_id": CHALLENGE_ID,
            "challenge_fingerprint": challenge.get("corpus_fingerprint"),
            "holdout_id": HOLDOUT_ID,
            "holdout_fingerprint": holdout.get("corpus_fingerprint"),
            "candidate_pool_fingerprint": pool_fp,
            "architecture_version": ARCHITECTURE_VERSION,
            "obligation_compiler_version": COMPILER_VERSION,
            "atomic_protocol_version": ATOMIC_PROTOCOL_VERSION,
            "deterministic_gate_version": DETERMINISTIC_GATE_VERSION,
            "aggregation_policy_version": AGGREGATION_POLICY_VERSION,
            "d110_diagnosis": diagnosis_summary(d110_diagnosis),
            "compiler_fixture_status": compiler_fixtures,
            "atomic_fixture_status": atomic_fixtures,
            "obligation_candidates": candidates,
            "screen_metrics": screen_metrics_summary,
            "challenge_metrics": challenge_metrics_summary,
            "selected_candidate": selected_candidate,
            "incumbent_ta": incumbent_ta,
            "authorization_id": authorization_id,
            "claim_id": claim_id,
            "holdout_run_id": holdout_run_id,
            "te_holdout_metrics": te_holdout_metrics,
            "ta_holdout_metrics": ta_holdout_metrics,
            "selection_decision": selection_decision,
            "terminal_decision": terminal,
            "pair_status": pair_status,
            "promotion_status": PROMOTION_STATUS,
            "main_agent_calls": self._main_agent_calls,
            "evaluator_calls": self._evaluator_calls,
            "compiler_ok": compiler_ok,
            "atomic_ok": atomic_ok,
            "pipeline_ok": pipeline_ok,
            "consumed_auths_ok": consumed_ok,
            "d110_shared_pipeline_defect": d110_shared_pipeline_defect,
            "holdout_run": holdout_run,
            "notice": NOTICE,
            "evidence": evidence,
            "created_at": now,
            "completed_at": now,
        }
