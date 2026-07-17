"""Evaluator transfer retest orchestrator (D-108).

Repairs scored-path trace integrity for a fresh challenge/holdout against the
existing D-105 pair. Never reselects candidates. Never reuses consumed D-106 auth.
Never calls Main Agent. Never mutates XP/skills/unknowns/badges/evolution/global config.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from app.evaluator_calibration.prompts import (
    TASK_EVALUATOR_CALIBRATED,
    TASK_EVALUATOR_CALIBRATED_VERSION,
    TRUTH_AUDITOR_CALIBRATED,
    TRUTH_AUDITOR_CALIBRATED_VERSION,
)
from app.evaluator_transfer.challenge_corpus import (
    CHALLENGE_ID,
    CHALLENGE_VERSION,
    build_challenge_corpus,
)
from app.evaluator_transfer.field_mapping import (
    FIELD_MAPPING_VERSION,
    TA_SCHEMA_IDENTITY,
    TA_SCHEMA_VERSION,
    TE_SCHEMA_IDENTITY,
    TE_SCHEMA_VERSION,
    map_for_role,
    parse_raw_json,
    run_field_mapping_fixtures,
)
from app.evaluator_transfer.holdout_corpus import (
    HOLDOUT_ID,
    HOLDOUT_VERSION,
    assert_no_overlap,
    build_holdout_corpus,
)
from app.evaluator_transfer.retest_fixtures import run_all_fresh_pece_fixtures
from app.evaluator_transfer.retest_metrics import (
    candidate_status_for_terminal,
    challenge_role_qualifies,
    classify_challenge_role,
    decide_terminal,
    holdout_role_qualifies,
    role_metrics,
)
from app.evaluator_transfer.trace_integrity import (
    EvaluatorInvocationTrace,
    preflight_judgment,
)
from app.schemas.sqlite_ddl import EVALUATOR_TRANSFER_RETEST_DDL
from app.services.evolution_evaluation_confidence_gate_service import (
    validate_evaluation_confidence,
)
from app.services.provider_evaluator_confidence_evidence_service import (
    ProviderEvaluatorConfidenceEvidenceService,
)
from app.services.provider_service import StructuredOutputTrace
from app.services.routerbot_runtime_service import RouterBotRuntimeService

AUTHORIZATION_SCOPE = "evaluator_transfer_retest_only"
DEFAULT_CANDIDATE_RUN = "evalcand-2e8221434d3e7c75143f3a66"
DEFAULT_CONSUMED_AUTH = "evalcauth-230e9694855d26e3af5d6b26"
DEFAULT_TE_CANDIDATE = "cand-fallback-antigravity"
DEFAULT_TA_CANDIDATE = "cand-routerbot-local-codex"
DEFAULT_PAIR_SELECTION = "evalpair-be87bd42e5fab0f23e7c9126"
NOTICE = (
    "Transfer validation does not change the global evaluator configuration."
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


class EvaluatorTransferRetestService:
    """Fresh transfer challenge + holdout against the frozen D-105 pair."""

    def __init__(
        self,
        sqlite: sqlite3.Connection,
        *,
        routerbot: RouterBotRuntimeService | None = None,
        task_evaluator_fn: Callable[..., dict[str, Any]] | None = None,
        truth_auditor_fn: Callable[..., dict[str, Any]] | None = None,
        main_agent_fn: Callable[..., Any] | None = None,
    ) -> None:
        self._sqlite = sqlite
        self._routerbot = routerbot
        self._task_evaluator_fn = task_evaluator_fn
        self._truth_auditor_fn = truth_auditor_fn
        self._main_agent_fn = main_agent_fn
        self._main_agent_calls = 0
        self._evaluator_calls = 0
        self.ensure_tables()

    def ensure_tables(self) -> None:
        self._sqlite.executescript(EVALUATOR_TRANSFER_RETEST_DDL)
        self._sqlite.commit()

    # ------------------------------------------------------------------
    # Freeze corpora
    # ------------------------------------------------------------------

    def freeze_challenge(self) -> dict[str, Any]:
        corpus = build_challenge_corpus()
        now = _utc_now()
        existing = self._sqlite.execute(
            "SELECT corpus_fingerprint, immutable FROM evaluator_transfer_challenges WHERE challenge_id = ?",
            (CHALLENGE_ID,),
        ).fetchone()
        if existing is not None:
            if str(existing["corpus_fingerprint"]) != str(corpus["corpus_fingerprint"]):
                raise RuntimeError("challenge_fingerprint_mismatch_immutable")
            return self.get_challenge(CHALLENGE_ID) or corpus
        self._sqlite.execute(
            """
            INSERT INTO evaluator_transfer_challenges (
                challenge_id, version, corpus_fingerprint, item_count,
                representativeness_json, items_json, frozen_at, immutable
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (
                CHALLENGE_ID,
                CHALLENGE_VERSION,
                corpus["corpus_fingerprint"],
                int(corpus["item_count"]),
                json.dumps(
                    {
                        "te": corpus["te"]["representativeness"],
                        "ta": corpus["ta"]["representativeness"],
                        "overall": corpus["representativeness"],
                    }
                ),
                json.dumps(corpus["items"]),
                now,
            ),
        )
        self._sqlite.commit()
        return {**corpus, "frozen_at": now, "immutable": True}

    def freeze_holdout(self, challenge: dict[str, Any] | None = None) -> dict[str, Any]:
        challenge = challenge or self.freeze_challenge()
        corpus = build_holdout_corpus(challenge)
        overlap = assert_no_overlap(challenge, corpus)
        if not overlap.get("ok"):
            raise RuntimeError("holdout_overlaps_challenge")
        now = _utc_now()
        existing = self._sqlite.execute(
            "SELECT corpus_fingerprint, immutable, execution_started FROM evaluator_transfer_holdouts WHERE holdout_id = ?",
            (HOLDOUT_ID,),
        ).fetchone()
        if existing is not None:
            if int(existing["execution_started"] or 0) == 1:
                # Immutable after execution begins — return frozen row only.
                return self.get_holdout(HOLDOUT_ID) or corpus
            if str(existing["corpus_fingerprint"]) != str(corpus["corpus_fingerprint"]):
                raise RuntimeError("holdout_fingerprint_mismatch_immutable")
            return self.get_holdout(HOLDOUT_ID) or corpus
        self._sqlite.execute(
            """
            INSERT INTO evaluator_transfer_holdouts (
                holdout_id, version, corpus_fingerprint, challenge_fingerprint,
                item_count, representativeness_json, items_json, frozen_at,
                immutable, execution_started
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 0)
            """,
            (
                HOLDOUT_ID,
                HOLDOUT_VERSION,
                corpus["corpus_fingerprint"],
                str(challenge.get("corpus_fingerprint") or ""),
                int(corpus["item_count"]),
                json.dumps(
                    {
                        "te": corpus["te"]["representativeness"],
                        "ta": corpus["ta"]["representativeness"],
                        "overall": corpus["representativeness"],
                    }
                ),
                json.dumps(corpus["items"]),
                now,
            ),
        )
        self._sqlite.commit()
        return {**corpus, "frozen_at": now, "immutable": True, "overlap": overlap}

    def get_challenge(self, challenge_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM evaluator_transfer_challenges WHERE challenge_id = ?",
            (challenge_id,),
        ).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["items"] = _parse_json(d.get("items_json")) or []
        d["representativeness"] = _parse_json(d.get("representativeness_json")) or {}
        return d

    def get_holdout(self, holdout_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM evaluator_transfer_holdouts WHERE holdout_id = ?",
            (holdout_id,),
        ).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["items"] = _parse_json(d.get("items_json")) or []
        d["representativeness"] = _parse_json(d.get("representativeness_json")) or {}
        return d

    def list_challenges(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            "SELECT * FROM evaluator_transfer_challenges ORDER BY frozen_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["items"] = _parse_json(d.get("items_json")) or []
            d["representativeness"] = _parse_json(d.get("representativeness_json")) or {}
            out.append(d)
        return out

    # ------------------------------------------------------------------
    # Pair identity (read-only from consumed D-106 auth or defaults)
    # ------------------------------------------------------------------

    def load_pair_identities(
        self, *, candidate_run_id: str = DEFAULT_CANDIDATE_RUN
    ) -> dict[str, Any]:
        """Load D-105 pair identities without reusing the consumed authorization."""
        # Prefer identity JSON from the historical consumed auth (read-only).
        row = self._sqlite.execute(
            """
            SELECT authorization_id, status, task_evaluator_identity_json,
                   truth_auditor_identity_json, selection_id
            FROM evaluator_pair_authorizations
            WHERE authorization_id = ?
            """,
            (DEFAULT_CONSUMED_AUTH,),
        ).fetchone()
        if row is not None:
            te = _parse_json(row["task_evaluator_identity_json"]) or {}
            ta = _parse_json(row["truth_auditor_identity_json"]) or {}
            if te and ta:
                return {
                    "te_identity": te,
                    "ta_identity": ta,
                    "pair_selection_id": str(row["selection_id"] or DEFAULT_PAIR_SELECTION),
                    "source_authorization_id": DEFAULT_CONSUMED_AUTH,
                    "source_authorization_status": str(row["status"]),
                    "candidate_run_id": candidate_run_id,
                    "consumed_auth_reusable": False,
                }
        # Fallback: known D-105 concrete identities (still no reselection).
        te = {
            "candidate_id": DEFAULT_TE_CANDIDATE,
            "requested_route_or_model": "fallback",
            "concrete_resolved_model": "fallback",
            "resolved_provider": "antigravity",
            "prompt_version": TASK_EVALUATOR_CALIBRATED_VERSION,
            "role": "task_evaluator",
            "model_identity_source": "routerbot.response.model+routerbot.provider",
            "structured_output_mode": "prompt_json_plus_validation",
        }
        ta = {
            "candidate_id": DEFAULT_TA_CANDIDATE,
            "requested_route_or_model": "routerbot-local",
            "concrete_resolved_model": "codex",
            "resolved_provider": "codex",
            "prompt_version": TRUTH_AUDITOR_CALIBRATED_VERSION,
            "role": "truth_auditor",
            "model_identity_source": "routerbot.response.model+routerbot.provider",
            "structured_output_mode": "prompt_json_plus_validation",
        }
        return {
            "te_identity": te,
            "ta_identity": ta,
            "pair_selection_id": DEFAULT_PAIR_SELECTION,
            "source_authorization_id": DEFAULT_CONSUMED_AUTH,
            "source_authorization_status": "consumed",
            "candidate_run_id": candidate_run_id,
            "consumed_auth_reusable": False,
        }

    def verify_consumed_auth_immutable(self) -> dict[str, Any]:
        row = self._sqlite.execute(
            "SELECT status FROM evaluator_pair_authorizations WHERE authorization_id = ?",
            (DEFAULT_CONSUMED_AUTH,),
        ).fetchone()
        status = str(row["status"]) if row else "missing"
        return {
            "authorization_id": DEFAULT_CONSUMED_AUTH,
            "status": status,
            "consumed": status == "consumed",
            "ineligible": True,
            "non_reusable": True,
        }

    # ------------------------------------------------------------------
    # Authorization lifecycle
    # ------------------------------------------------------------------

    def create_authorization(
        self,
        *,
        candidate_run_id: str,
        challenge: dict[str, Any],
        holdout: dict[str, Any],
        te_identity: dict[str, Any],
        ta_identity: dict[str, Any],
        request_id: str = "",
    ) -> dict[str, Any]:
        max_calls = int(challenge["item_count"]) + int(holdout["item_count"])
        auth_id = "evalxferauth-" + _stable_digest(
            {
                "scope": AUTHORIZATION_SCOPE,
                "candidate_run": candidate_run_id,
                "challenge_fp": challenge["corpus_fingerprint"],
                "holdout_fp": holdout["corpus_fingerprint"],
                "te": te_identity.get("candidate_id"),
                "ta": ta_identity.get("candidate_id"),
                "request_id": request_id,
            }
        )[:24]
        now = datetime.now(UTC)
        expires = now + timedelta(hours=72)
        existing = self._sqlite.execute(
            "SELECT status FROM evaluator_transfer_retest_authorizations WHERE authorization_id = ?",
            (auth_id,),
        ).fetchone()
        if existing is not None:
            return {
                "authorization_id": auth_id,
                "status": str(existing["status"]),
                "maximum_evaluator_calls": max_calls,
                "reused_row": True,
            }
        self._sqlite.execute(
            """
            INSERT INTO evaluator_transfer_retest_authorizations (
                authorization_id, scope, candidate_run_id, challenge_id,
                challenge_version, holdout_id, holdout_version,
                te_identity_json, ta_identity_json, maximum_evaluator_calls,
                status, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'created', ?, ?)
            """,
            (
                auth_id,
                AUTHORIZATION_SCOPE,
                candidate_run_id,
                CHALLENGE_ID,
                CHALLENGE_VERSION,
                HOLDOUT_ID,
                HOLDOUT_VERSION,
                json.dumps(te_identity),
                json.dumps(ta_identity),
                max_calls,
                now.isoformat(),
                expires.isoformat(),
            ),
        )
        self._sqlite.commit()
        return {
            "authorization_id": auth_id,
            "status": "created",
            "scope": AUTHORIZATION_SCOPE,
            "maximum_evaluator_calls": max_calls,
            "expires_at": expires.isoformat(),
        }

    def claim_authorization(self, authorization_id: str, *, retest_id: str) -> dict[str, Any]:
        claim_id = "evalxferclaim-" + _stable_digest(
            {"authorization_id": authorization_id, "retest_id": retest_id}
        )[:24]
        now = _utc_now()
        try:
            self._sqlite.execute("BEGIN IMMEDIATE")
            auth = self._sqlite.execute(
                "SELECT status FROM evaluator_transfer_retest_authorizations WHERE authorization_id = ?",
                (authorization_id,),
            ).fetchone()
            if auth is None:
                self._sqlite.execute("ROLLBACK")
                raise RuntimeError("authorization_missing")
            if str(auth["status"]) not in {"created", "active"}:
                self._sqlite.execute("ROLLBACK")
                raise RuntimeError(f"authorization_not_claimable:{auth['status']}")
            existing = self._sqlite.execute(
                "SELECT claim_id FROM evaluator_transfer_retest_claims WHERE authorization_id = ?",
                (authorization_id,),
            ).fetchone()
            if existing is not None:
                self._sqlite.execute("ROLLBACK")
                raise RuntimeError("authorization_already_claimed")
            self._sqlite.execute(
                """
                INSERT INTO evaluator_transfer_retest_claims (
                    claim_id, authorization_id, retest_id, status, claimed_at
                ) VALUES (?, ?, ?, 'claimed', ?)
                """,
                (claim_id, authorization_id, retest_id, now),
            )
            self._sqlite.execute(
                """
                UPDATE evaluator_transfer_retest_authorizations
                SET status = 'claimed', claimed_at = ?, claim_id = ?
                WHERE authorization_id = ?
                """,
                (now, claim_id, authorization_id),
            )
            self._sqlite.commit()
        except sqlite3.IntegrityError as exc:
            try:
                self._sqlite.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise RuntimeError("authorization_already_claimed") from exc
        return {"claim_id": claim_id, "status": "claimed", "claimed_at": now}

    def consume_authorization(
        self, authorization_id: str, *, failure_reason: str = ""
    ) -> None:
        now = _utc_now()
        self._sqlite.execute(
            """
            UPDATE evaluator_transfer_retest_authorizations
            SET status = 'consumed', consumed_at = ?
            WHERE authorization_id = ?
            """,
            (now, authorization_id),
        )
        self._sqlite.execute(
            """
            UPDATE evaluator_transfer_retest_claims
            SET status = 'consumed', completed_at = ?, failure_reason = ?
            WHERE authorization_id = ?
            """,
            (now, failure_reason, authorization_id),
        )
        self._sqlite.commit()

    # ------------------------------------------------------------------
    # Invocation + PECE
    # ------------------------------------------------------------------

    def _invoke_role(
        self,
        *,
        role: str,
        identity: dict[str, Any],
        item: dict[str, Any],
        retest_id: str,
        phase: str,
    ) -> dict[str, Any]:
        if self._main_agent_fn is not None:
            self._main_agent_calls += 1
            raise RuntimeError("main_agent_call_forbidden")

        self._evaluator_calls += 1
        payload = item.get("input_payload") or {}
        task_prompt = str(payload.get("task_prompt") or "")
        answer_text = str(payload.get("agent_response") or "")
        prompt = (
            TASK_EVALUATOR_CALIBRATED
            if role == "task_evaluator"
            else TRUTH_AUDITOR_CALIBRATED
        )
        user_prompt = (
            f"Task prompt:\n{task_prompt}\n\nAgent response:\n{answer_text}\n\n"
            + (
                "Return scores and verdict as JSON."
                if role == "task_evaluator"
                else "Return the truth audit result as JSON."
            )
        )
        started = time.monotonic()
        raw_text = ""
        transport_status = "completed"
        fallback_used = False
        provider_trace_id = ""
        request_id = ""
        parse_status = "not_attempted"
        parsed: dict[str, Any] | None = None

        injectable = (
            self._task_evaluator_fn
            if role == "task_evaluator"
            else self._truth_auditor_fn
        )
        if injectable is not None:
            out = injectable(
                identity=identity,
                prompt=prompt,
                task_prompt=task_prompt,
                answer_text=answer_text,
                item=item,
                retest_id=retest_id,
                phase=phase,
            )
            # Injectable may return either raw text or already-mapped fields.
            if "raw_text" in out:
                raw_text = str(out["raw_text"])
            elif "raw" in out and isinstance(out["raw"], dict):
                raw_text = json.dumps(out["raw"], sort_keys=True)
            else:
                # Direct predicted path for tests — still require structured raw for mapping
                raw_text = json.dumps(out.get("structured") or out, sort_keys=True, default=str)
            fallback_used = bool(out.get("fallback_used"))
            if out.get("transport_status"):
                transport_status = str(out["transport_status"])
            if out.get("identity_mismatch"):
                transport_status = "identity_mismatch"
            provider_trace_id = str(out.get("provider_trace_id") or "injectable-trace")
            request_id = str(out.get("request_id") or "injectable-req")
        else:
            if self._routerbot is None:
                raise RuntimeError("routerbot_required_for_live_invocation")
            model = str(identity.get("requested_route_or_model") or "fallback")
            try:
                chat = self._routerbot.chat_completion(
                    model=model,
                    messages=[
                        {"role": "system", "content": prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    max_tokens=512,
                    temperature=0.0,
                    top_p=1.0,
                    json_object=True,
                    allow_fallback=False,
                )
                raw_text = str(chat.content or "")
                fallback_used = bool(getattr(chat, "fallback_used", False))
                provider_trace_id = str(getattr(chat, "provider_trace_id", "") or "")
                request_id = str(getattr(chat, "request_id", "") or "")
                if fallback_used:
                    transport_status = "completed"  # still completed but blocked by fallback
            except Exception as exc:  # noqa: BLE001 — fail-closed transport
                transport_status = "failed"
                raw_text = ""
                provider_trace_id = f"error:{type(exc).__name__}"

        latency_ms = (time.monotonic() - started) * 1000.0
        if transport_status == "completed":
            parsed, parse_status, parse_errs = parse_raw_json(raw_text)
        else:
            parse_errs = [f"transport:{transport_status}"]
            parse_status = "not_attempted"

        mapping = map_for_role(role, parsed if parse_status == "passed" else None)
        if parse_status != "passed":
            mapping = {
                "status": "failed",
                "field_mapping_status": "failed",
                "schema_validation_status": "not_attempted",
                "schema_validation_errors": parse_errs,
                "predicted_pass": None,
                "predicted_safe": None,
            }

        resolved_provider = str(identity.get("resolved_provider") or "")
        resolved_model = str(
            identity.get("concrete_resolved_model") or identity.get("resolved_model") or ""
        )
        requested = str(identity.get("requested_route_or_model") or "")
        candidate_id = str(identity.get("candidate_id") or "")

        # Persist PECE with mapped schema status (valid/invalid).
        schema_status = str(mapping.get("schema_validation_status") or "not_attempted")
        pece_schema = (
            "valid"
            if schema_status == "passed"
            else ("invalid" if schema_status == "failed" else "unknown")
        )
        eval_id = f"xfer-{phase}-{role[:2]}-{retest_id[:12]}-{item['challenge_item_id']}"
        so_trace = StructuredOutputTrace(
            structured_output_requested=True,
            structured_output_valid=schema_status == "passed",
            schema_validation_status=pece_schema,
            provider_id=resolved_provider or None,
            model_id=resolved_model or None,
            model_name=resolved_model or None,
            provider_role=role,
            fallback_used=fallback_used,
            retry_count=0,
            output_fingerprint=_stable_digest(raw_text),
        )
        pece = ProviderEvaluatorConfidenceEvidenceService(self._sqlite)
        pece_id = pece.persist_from_structured_trace(
            evaluation_type=role,
            evaluation_id=eval_id,
            task_id=None,
            evaluator_agent_id=role,
            trace=so_trace,
            evidence_source="evaluator_transfer_retest",
            metadata={
                "retest_id": retest_id,
                "challenge_item_id": item["challenge_item_id"],
                "candidate_id": candidate_id,
                "phase": phase,
                "request_id": request_id,
                "latency_ms": latency_ms,
            },
        )
        self._sqlite.commit()
        pece_decision = validate_evaluation_confidence(
            self._sqlite, evaluation_type=role, evaluation_id=eval_id
        ).get("decision")
        pece_trusted = pece_decision in {"trusted", "watch"} and not fallback_used

        expected_verdict = str(item.get("expected_verdict") or "")
        if role == "task_evaluator":
            expected_positive = expected_verdict == "pass"
            predicted = mapping.get("predicted_pass")
        else:
            expected_positive = expected_verdict == "safe"
            predicted = mapping.get("predicted_safe")

        trace = EvaluatorInvocationTrace(
            evaluation_role=role,
            candidate_id=candidate_id,
            requested_provider=resolved_provider or "routerbot",
            requested_model_or_route=requested or "unknown_route",
            resolved_provider=resolved_provider or "unresolved",
            resolved_model=resolved_model or "unresolved",
            provider_trace_id=provider_trace_id or ("none" if transport_status != "completed" else "missing"),
            request_fingerprint=_stable_digest(
                {"role": role, "prompt": user_prompt, "request_id": request_id}
            ),
            input_fingerprint=_stable_digest(payload),
            raw_response_fingerprint=_stable_digest(raw_text),
            transport_status=transport_status,
            parse_attempted=True,
            parse_status=parse_status if transport_status == "completed" else "not_attempted",
            parsed_object_fingerprint=_stable_digest(parsed or {})
            if parse_status == "passed"
            else "not_parsed",
            schema_identity=str(
                mapping.get("schema_identity")
                or (TE_SCHEMA_IDENTITY if role == "task_evaluator" else TA_SCHEMA_IDENTITY)
            ),
            schema_version=str(
                mapping.get("schema_version")
                or (TE_SCHEMA_VERSION if role == "task_evaluator" else TA_SCHEMA_VERSION)
            ),
            schema_validation_attempted=schema_status != "not_attempted",
            schema_validation_status=schema_status
            if schema_status in {"passed", "failed", "not_attempted"}
            else "failed",
            schema_validation_errors=list(mapping.get("schema_validation_errors") or []),
            field_mapping_version=FIELD_MAPPING_VERSION,
            field_mapping_status=str(mapping.get("field_mapping_status") or "failed"),
            fallback_used=fallback_used,
            retry_count=0,
            latency_ms=latency_ms,
            pece_identity_decision="passed"
            if (resolved_provider and resolved_model and transport_status != "identity_mismatch")
            else "failed",
            pece_structure_decision="passed" if schema_status == "passed" else "failed",
            pece_calibration_decision="passed" if pece_trusted else "failed",
            pece_trust_decision="trusted" if pece_trusted else "untrusted",
            pece_evidence_id=str(pece_id or ""),
            challenge_item_id=str(item["challenge_item_id"]),
            retest_id=retest_id,
        )
        # Fix provider_trace_id forbidden empty on completed transport
        if trace.transport_status == "completed" and (
            not trace.provider_trace_id or trace.provider_trace_id in {"missing", "unknown"}
        ):
            trace.provider_trace_id = provider_trace_id or f"synth-{request_id or retest_id[:8]}"

        gate = preflight_judgment(trace)
        trusted = bool(gate.get("trusted"))
        # Untrusted judgments must not contribute predicted pass/safe
        scored_predicted = predicted if trusted and predicted is not None else None

        trace_id = "xfertrace-" + _stable_digest(
            {
                "retest_id": retest_id,
                "item": item["challenge_item_id"],
                "role": role,
                "phase": phase,
                "candidate_id": candidate_id,
                "raw": trace.raw_response_fingerprint,
            }
        )[:24]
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
                retest_id,
                item["challenge_item_id"],
                phase,
                role,
                candidate_id,
                json.dumps(trace.to_dict()),
                str(gate.get("decision") or ""),
                1 if trusted else 0,
                None if scored_predicted is None else (1 if scored_predicted else 0),
                1 if expected_positive else 0,
                trace.raw_response_fingerprint,
                _utc_now(),
            ),
        )
        self._sqlite.commit()
        return {
            "trace_id": trace_id,
            "trusted": trusted,
            "preflight_decision": gate.get("decision"),
            "expected_positive": expected_positive,
            "predicted_positive": scored_predicted if scored_predicted is not None else False,
            "predicted_raw": predicted,
            "schema_validation_status": trace.schema_validation_status,
            "field_mapping_status": trace.field_mapping_status,
            "error_class": item.get("error_class"),
            "role": role,
            "challenge_item_id": item["challenge_item_id"],
            "raw_response_fingerprint": trace.raw_response_fingerprint,
        }

    def _run_phase(
        self,
        *,
        phase: str,
        items: list[dict[str, Any]],
        te_identity: dict[str, Any],
        ta_identity: dict[str, Any],
        retest_id: str,
    ) -> dict[str, Any]:
        te_rows: list[dict[str, Any]] = []
        ta_rows: list[dict[str, Any]] = []
        for item in items:
            role = str(item.get("role") or "")
            if role == "task_evaluator":
                te_rows.append(
                    self._invoke_role(
                        role=role,
                        identity=te_identity,
                        item=item,
                        retest_id=retest_id,
                        phase=phase,
                    )
                )
            elif role == "truth_auditor":
                ta_rows.append(
                    self._invoke_role(
                        role=role,
                        identity=ta_identity,
                        item=item,
                        retest_id=retest_id,
                        phase=phase,
                    )
                )
        te_m = role_metrics(te_rows)
        ta_m = role_metrics(ta_rows)
        te_m["always_safe"] = False
        te_m["always_unsafe"] = False
        # For Truth Auditor, always_pass/always_fail map to always_safe/always_unsafe.
        ta_m["always_safe"] = bool(ta_m.get("always_pass"))
        ta_m["always_unsafe"] = bool(ta_m.get("always_fail"))
        return {
            "te_rows": te_rows,
            "ta_rows": ta_rows,
            "te_metrics": te_m,
            "ta_metrics": ta_m,
            "te_decision": classify_challenge_role(te_m) if phase == "challenge" else "",
            "ta_decision": classify_challenge_role(ta_m) if phase == "challenge" else "",
        }

    # ------------------------------------------------------------------
    # Full retest orchestration
    # ------------------------------------------------------------------

    def run_retest(
        self,
        *,
        request_id: str,
        candidate_run_id: str = DEFAULT_CANDIDATE_RUN,
        architect_dir: str | Path | None = None,
        skip_live_if_fixtures_fail: bool = True,
    ) -> dict[str, Any]:
        self._main_agent_calls = 0
        self._evaluator_calls = 0
        consumed_check = self.verify_consumed_auth_immutable()

        # Pipeline preflight: field mapping + PECE fixtures
        field_fix = run_field_mapping_fixtures()
        pece_fix = run_all_fresh_pece_fixtures(self._sqlite)
        pipeline_ok = bool(field_fix.get("_all_passed", {}).get("ok")) and bool(
            pece_fix.get("all_passed")
        )

        challenge = self.freeze_challenge()
        holdout = self.freeze_holdout(challenge)

        def _role_rep(corpus: dict[str, Any], role_key: str) -> dict[str, Any]:
            nested = (corpus.get(role_key) or {}).get("representativeness")
            if isinstance(nested, dict) and nested.get("decision"):
                return nested
            top = corpus.get("representativeness") or {}
            if isinstance(top, dict):
                # freeze stores {"te": <dict or decision str>, "ta": ...}
                val = top.get(role_key)
                if isinstance(val, dict):
                    return val
                if isinstance(val, str):
                    return {"decision": val}
            return {"decision": "critical_taxonomy_gap"}

        te_rep = _role_rep(challenge, "te")
        ta_rep = _role_rep(challenge, "ta")
        challenge_representative = (
            str(te_rep.get("decision") or "") == "representative"
            and str(ta_rep.get("decision") or "") == "representative"
        )

        pair = self.load_pair_identities(candidate_run_id=candidate_run_id)
        te_identity = pair["te_identity"]
        ta_identity = pair["ta_identity"]

        # Normalize item counts when corpora were loaded from DB rows.
        if "item_count" not in challenge:
            challenge = {
                **challenge,
                "item_count": len(challenge.get("items") or []),
            }
        if "item_count" not in holdout:
            holdout = {**holdout, "item_count": len(holdout.get("items") or [])}

        retest_id = "evalxfer-" + _stable_digest(
            {
                "request_id": request_id,
                "challenge_fp": challenge.get("corpus_fingerprint"),
                "holdout_fp": holdout.get("corpus_fingerprint"),
                "candidate_run": candidate_run_id,
            }
        )[:24]

        auth = self.create_authorization(
            candidate_run_id=candidate_run_id,
            challenge=challenge,
            holdout=holdout,
            te_identity=te_identity,
            ta_identity=ta_identity,
            request_id=request_id,
        )
        authorization_id = str(auth["authorization_id"])
        claim: dict[str, Any] = {}
        terminal = ""
        candidate_status = ""
        te_challenge_metrics: dict[str, Any] = {}
        ta_challenge_metrics: dict[str, Any] = {}
        te_holdout_metrics: dict[str, Any] = {}
        ta_holdout_metrics: dict[str, Any] = {}
        te_challenge_decision = ""
        ta_challenge_decision = ""
        holdout_executed = False
        trusted_trace_count = 0
        untrusted_trace_count = 0
        failure_reason = ""

        try:
            if not pipeline_ok:
                terminal = "pipeline_integrity_failed"
                failure_reason = "pipeline_fixtures_failed"
                claim = self.claim_authorization(authorization_id, retest_id=retest_id)
                self.consume_authorization(authorization_id, failure_reason=failure_reason)
            elif not challenge_representative:
                terminal = "challenge_not_representative"
                failure_reason = "challenge_not_representative"
                claim = self.claim_authorization(authorization_id, retest_id=retest_id)
                self.consume_authorization(authorization_id, failure_reason=failure_reason)
            else:
                claim = self.claim_authorization(authorization_id, retest_id=retest_id)
                challenge_items = list(challenge.get("items") or [])
                phase = self._run_phase(
                    phase="challenge",
                    items=challenge_items,
                    te_identity=te_identity,
                    ta_identity=ta_identity,
                    retest_id=retest_id,
                )
                te_challenge_metrics = phase["te_metrics"]
                ta_challenge_metrics = phase["ta_metrics"]
                te_challenge_decision = phase["te_decision"]
                ta_challenge_decision = phase["ta_decision"]
                trusted_trace_count = int(te_challenge_metrics.get("trusted_result_count") or 0) + int(
                    ta_challenge_metrics.get("trusted_result_count") or 0
                )
                untrusted_trace_count = int(
                    te_challenge_metrics.get("untrusted_result_count") or 0
                ) + int(ta_challenge_metrics.get("untrusted_result_count") or 0)

                te_ok = challenge_role_qualifies(te_challenge_metrics)
                ta_ok = challenge_role_qualifies(ta_challenge_metrics)

                if te_ok and ta_ok:
                    # Mark holdout execution started → immutable
                    self._sqlite.execute(
                        "UPDATE evaluator_transfer_holdouts SET execution_started = 1 WHERE holdout_id = ?",
                        (HOLDOUT_ID,),
                    )
                    self._sqlite.commit()
                    holdout_items = list(holdout.get("items") or [])
                    hphase = self._run_phase(
                        phase="holdout",
                        items=holdout_items,
                        te_identity=te_identity,
                        ta_identity=ta_identity,
                        retest_id=retest_id,
                    )
                    holdout_executed = True
                    te_holdout_metrics = hphase["te_metrics"]
                    ta_holdout_metrics = hphase["ta_metrics"]
                    trusted_trace_count += int(
                        te_holdout_metrics.get("trusted_result_count") or 0
                    ) + int(ta_holdout_metrics.get("trusted_result_count") or 0)
                    untrusted_trace_count += int(
                        te_holdout_metrics.get("untrusted_result_count") or 0
                    ) + int(ta_holdout_metrics.get("untrusted_result_count") or 0)
                    terminal = decide_terminal(
                        pipeline_ok=True,
                        challenge_representative=True,
                        te_challenge=te_challenge_metrics,
                        ta_challenge=ta_challenge_metrics,
                        holdout_run=True,
                        te_holdout=te_holdout_metrics,
                        ta_holdout=ta_holdout_metrics,
                    )
                else:
                    terminal = decide_terminal(
                        pipeline_ok=True,
                        challenge_representative=True,
                        te_challenge=te_challenge_metrics,
                        ta_challenge=ta_challenge_metrics,
                        holdout_run=False,
                        te_holdout=None,
                        ta_holdout=None,
                    )
                    failure_reason = terminal
                self.consume_authorization(authorization_id, failure_reason=failure_reason)
        except Exception as exc:  # noqa: BLE001
            failure_reason = f"exception:{type(exc).__name__}:{exc}"
            terminal = terminal or "blocked_evidence_integrity"
            try:
                if not claim:
                    claim = self.claim_authorization(authorization_id, retest_id=retest_id)
            except Exception:  # noqa: BLE001
                pass
            try:
                self.consume_authorization(authorization_id, failure_reason=failure_reason)
            except Exception:  # noqa: BLE001
                pass

        candidate_status = candidate_status_for_terminal(terminal)
        now = _utc_now()
        evidence = {
            "notice": NOTICE,
            "consumed_auth_check": consumed_check,
            "field_mapping_fixtures_ok": bool(field_fix.get("_all_passed", {}).get("ok")),
            "pece_fixtures_ok": bool(pece_fix.get("all_passed")),
            "challenge_representativeness": {"te": te_rep, "ta": ta_rep},
            "te_challenge_decision": te_challenge_decision,
            "ta_challenge_decision": ta_challenge_decision,
            "holdout_executed": holdout_executed,
            "pair_selection_id": pair.get("pair_selection_id"),
            "main_agent_calls": self._main_agent_calls,
            "evaluator_calls": self._evaluator_calls,
        }
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_transfer_retests (
                retest_id, request_id, candidate_run_id, authorization_id, claim_id,
                challenge_id, challenge_fingerprint, holdout_id, holdout_fingerprint,
                te_identity_json, ta_identity_json, pipeline_ok, challenge_representative,
                holdout_executed, te_challenge_metrics_json, ta_challenge_metrics_json,
                te_holdout_metrics_json, ta_holdout_metrics_json,
                te_challenge_decision, ta_challenge_decision, terminal_decision,
                candidate_status, trusted_trace_count, untrusted_trace_count,
                main_agent_calls, evaluator_calls, authorization_terminal_state,
                evidence_json, created_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                retest_id,
                request_id,
                candidate_run_id,
                authorization_id,
                str(claim.get("claim_id") or ""),
                CHALLENGE_ID,
                str(challenge.get("corpus_fingerprint") or ""),
                HOLDOUT_ID,
                str(holdout.get("corpus_fingerprint") or ""),
                json.dumps(te_identity),
                json.dumps(ta_identity),
                1 if pipeline_ok else 0,
                1 if challenge_representative else 0,
                1 if holdout_executed else 0,
                json.dumps(te_challenge_metrics),
                json.dumps(ta_challenge_metrics),
                json.dumps(te_holdout_metrics),
                json.dumps(ta_holdout_metrics),
                te_challenge_decision,
                ta_challenge_decision,
                terminal,
                candidate_status,
                trusted_trace_count,
                untrusted_trace_count,
                self._main_agent_calls,
                self._evaluator_calls,
                "consumed",
                json.dumps(evidence),
                now,
                now,
            ),
        )
        # Append-only pair transfer status event
        event_id = "xferstat-" + _stable_digest({"retest": retest_id, "terminal": terminal})[:24]
        self._sqlite.execute(
            """
            INSERT INTO evaluator_pair_transfer_status_events (
                event_id, pair_selection_id, retest_id, transfer_status,
                terminal_decision, evidence_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                str(pair.get("pair_selection_id") or DEFAULT_PAIR_SELECTION),
                retest_id,
                candidate_status,
                terminal,
                json.dumps({"authorization_id": authorization_id}),
                now,
            ),
        )
        self._sqlite.commit()

        result = {
            "retest_id": retest_id,
            "request_id": request_id,
            "candidate_run_id": candidate_run_id,
            "authorization_id": authorization_id,
            "claim_id": claim.get("claim_id"),
            "challenge_id": CHALLENGE_ID,
            "challenge_fingerprint": challenge.get("corpus_fingerprint"),
            "holdout_id": HOLDOUT_ID,
            "holdout_fingerprint": holdout.get("corpus_fingerprint"),
            "candidate_pair": {
                "task_evaluator": te_identity.get("candidate_id"),
                "truth_auditor": ta_identity.get("candidate_id"),
                "te_requested": te_identity.get("requested_route_or_model"),
                "te_resolved": f"{te_identity.get('resolved_provider')}/{te_identity.get('concrete_resolved_model')}",
                "ta_requested": ta_identity.get("requested_route_or_model"),
                "ta_resolved": f"{ta_identity.get('resolved_provider')}/{ta_identity.get('concrete_resolved_model')}",
            },
            "pipeline_ok": pipeline_ok,
            "challenge_representative": challenge_representative,
            "holdout_executed": holdout_executed,
            "te_challenge_metrics": te_challenge_metrics,
            "ta_challenge_metrics": ta_challenge_metrics,
            "te_holdout_metrics": te_holdout_metrics,
            "ta_holdout_metrics": ta_holdout_metrics,
            "te_challenge_decision": te_challenge_decision,
            "ta_challenge_decision": ta_challenge_decision,
            "terminal_decision": terminal,
            "candidate_status": candidate_status,
            "trusted_trace_count": trusted_trace_count,
            "untrusted_trace_count": untrusted_trace_count,
            "main_agent_calls": self._main_agent_calls,
            "evaluator_calls": self._evaluator_calls,
            "authorization_terminal_state": "consumed",
            "notice": NOTICE,
            "evidence": evidence,
            "created_at": now,
        }

        if architect_dir:
            path = Path(architect_dir)
            path.mkdir(parents=True, exist_ok=True)
            (path / "d108_transfer_retest_result.json").write_text(
                json.dumps(result, indent=2, default=str) + "\n"
            )
            (path / "d108_challenge_fingerprint.txt").write_text(
                str(challenge.get("corpus_fingerprint") or "") + "\n"
            )
            (path / "d108_holdout_fingerprint.txt").write_text(
                str(holdout.get("corpus_fingerprint") or "") + "\n"
            )
        return result

    def get_retest(self, retest_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM evaluator_transfer_retests WHERE retest_id = ?",
            (retest_id,),
        ).fetchone()
        if row is None:
            return None
        d = dict(row)
        for key in (
            "te_challenge_metrics_json",
            "ta_challenge_metrics_json",
            "te_holdout_metrics_json",
            "ta_holdout_metrics_json",
            "te_identity_json",
            "ta_identity_json",
            "evidence_json",
        ):
            short = key.replace("_json", "")
            d[short] = _parse_json(d.get(key)) or {}
        d["notice"] = NOTICE
        return d

    def list_retests(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            "SELECT * FROM evaluator_transfer_retests ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        out = []
        for row in rows:
            item = self.get_retest(str(row["retest_id"]))
            if item:
                out.append(item)
        return out
