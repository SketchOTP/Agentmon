"""Task Evaluator reselection orchestrator (D-109).

Reselects Task Evaluator via screen + challenge, then pairs holdout with
incumbent Truth Auditor. Composes EvaluatorTransferRetestService for invoke
and frozen challenge/holdout corpora. Never mutates global evaluator config.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.evaluator_calibration.prompts import TASK_EVALUATOR_CALIBRATED_VERSION
from app.evaluator_transfer.challenge_corpus import CHALLENGE_ID, CHALLENGE_VERSION
from app.evaluator_transfer.field_mapping import FIELD_MAPPING_VERSION, run_field_mapping_fixtures
from app.evaluator_transfer.holdout_corpus import HOLDOUT_ID, HOLDOUT_VERSION
from app.evaluator_transfer.retest_fixtures import run_all_fresh_pece_fixtures
from app.schemas.sqlite_ddl import TASK_EVALUATOR_RESELECTION_DDL
from app.services.evaluator_transfer_retest_service import EvaluatorTransferRetestService
from app.services.routerbot_runtime_service import RouterBotRuntimeService
from app.task_evaluator_reselection.discovery import discover_task_evaluator_candidates
from app.task_evaluator_reselection.policy import (
    AUTHORIZATION_SCOPE,
    DEFAULT_D106_CONSUMED_AUTH,
    DEFAULT_D108_CONSUMED_AUTH,
    DEFAULT_INCUMBENT_TA_IDENTITY,
    MAX_CHALLENGE,
    MAX_SCREEN,
    NOTICE,
    PROMOTION_STATUS,
    SELECTION_ADVANCED_TO_CHALLENGE,
    SELECTION_ELIMINATED_AT_CHALLENGE,
    SELECTION_ELIMINATED_AT_SCREEN,
    SELECTION_NOT_ADVANCED,
    SELECTION_PAIRED_HOLDOUT,
    SELECTION_POLICY_VERSION,
    SELECTION_SELECTED_TE_WINNER,
    decide_terminal,
    enrich_challenge_metrics,
    enrich_screen_metrics,
    holdout_qualifies,
    pair_status_for_terminal,
    rank_challenge_candidates,
    rank_screen_candidates,
    selection_decision_for_terminal,
)
from app.task_evaluator_reselection.screen_corpus import (
    SCREEN_ID,
    SCREEN_VERSION,
    assert_no_overlap_with_frozen,
    build_screen_corpus,
)

_ROLE_TE = "task_evaluator"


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


def _te_identity_from_candidate(cand: dict[str, Any]) -> dict[str, Any]:
    return {
        "candidate_id": str(cand.get("candidate_id") or ""),
        "requested_route_or_model": str(cand.get("requested_route_or_model") or ""),
        "concrete_resolved_model": str(cand.get("concrete_resolved_model") or ""),
        "resolved_provider": str(cand.get("resolved_provider") or ""),
        "prompt_version": TASK_EVALUATOR_CALIBRATED_VERSION,
        "role": _ROLE_TE,
        "model_identity_source": str(cand.get("model_identity_source") or ""),
        "structured_output_mode": str(cand.get("structured_output_capability") or ""),
    }


class TaskEvaluatorReselectionService:
    """Screen → challenge → pair holdout TE reselection pipeline."""

    def __init__(
        self,
        sqlite: sqlite3.Connection,
        *,
        routerbot: RouterBotRuntimeService | None = None,
        candidate_te_fns: dict[str, Callable[..., dict[str, Any]]] | None = None,
        truth_auditor_fn: Callable[..., dict[str, Any]] | None = None,
        task_evaluator_fn: Callable[..., dict[str, Any]] | None = None,
        skip_live_probe: bool = False,
        preprobed: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self._sqlite = sqlite
        self._routerbot = routerbot
        self._candidate_te_fns = dict(candidate_te_fns or {})
        self._truth_auditor_fn = truth_auditor_fn
        self._task_evaluator_fn = task_evaluator_fn
        self._skip_live_probe = skip_live_probe
        self._preprobed = preprobed
        self._retest = EvaluatorTransferRetestService(
            sqlite,
            routerbot=routerbot,
            task_evaluator_fn=task_evaluator_fn,
            truth_auditor_fn=truth_auditor_fn,
        )
        self._main_agent_calls = 0
        self._evaluator_calls = 0
        self.ensure_tables()

    def ensure_tables(self) -> None:
        self._sqlite.executescript(TASK_EVALUATOR_RESELECTION_DDL)
        self._sqlite.commit()
        self._retest.ensure_tables()

    # ------------------------------------------------------------------
    # Screen corpus
    # ------------------------------------------------------------------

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
            "SELECT * FROM task_evaluator_reselections WHERE selection_id = ?",
            (selection_id,),
        ).fetchone()
        if row is None:
            return None
        return self._selection_row_to_dict(row)

    def list_selections(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            "SELECT * FROM task_evaluator_reselections ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [self._selection_row_to_dict(row) for row in rows]

    def get_pair_holdout(self, holdout_run_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM evaluator_pair_holdouts WHERE holdout_run_id = ?",
            (holdout_run_id,),
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["te_metrics"] = _parse_json(data.get("te_metrics_json")) or {}
        data["ta_metrics"] = _parse_json(data.get("ta_metrics_json")) or {}
        return data

    def _selection_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for key, json_key in (
            ("candidates", "candidates_json"),
            ("screen_metrics", "screen_metrics_json"),
            ("challenge_metrics", "challenge_metrics_json"),
            ("selected_candidate", "selected_candidate_json"),
            ("incumbent_ta", "incumbent_ta_json"),
            ("te_holdout_metrics", "te_holdout_metrics_json"),
            ("ta_holdout_metrics", "ta_holdout_metrics_json"),
            ("evidence", "evidence_json"),
        ):
            data[key] = _parse_json(data.get(json_key)) or (
                {} if key != "candidates" else []
            )
        return data

    # ------------------------------------------------------------------
    # Consumed auth checks + discovery
    # ------------------------------------------------------------------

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
            # Missing is acceptable in fresh test DBs; present must stay consumed.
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

    def discover_candidates(self) -> dict[str, Any]:
        if self._routerbot is None:
            if self._preprobed and self._candidate_te_fns:
                mapped: list[dict[str, Any]] = []
                for route, identity in self._preprobed.items():
                    cid = f"cand-{route}-{identity.get('resolved_provider')}"
                    if cid not in self._candidate_te_fns and route not in {
                        k.split("-")[1] if "-" in k else k for k in self._candidate_te_fns
                    }:
                        # Prefer exact candidate_te_fns keys when provided
                        matching = [k for k in self._candidate_te_fns if route in k]
                        cid = matching[0] if matching else cid
                    mapped.append(
                        {
                            "candidate_id": cid,
                            "requested_route_or_model": route,
                            "concrete_resolved_model": str(identity.get("resolved_model") or ""),
                            "resolved_provider": str(identity.get("resolved_provider") or ""),
                            "underlying_identity": (
                                f"{identity.get('resolved_model')}/{identity.get('resolved_provider')}"
                            ),
                            "model_identity_source": str(
                                identity.get("identity_source") or "preprobed"
                            ),
                            "route_stability": "stable",
                            "structured_output_capability": "prompt_json_plus_validation",
                            "context_capability": 32768,
                            "availability": "available",
                            "eligibility": "eligible",
                            "eligibility_reason": "eligible",
                            "eligible_for_screen": True,
                            "is_stub": False,
                            "independence_class": "independent_model",
                        }
                    )
                eligible = mapped[:MAX_SCREEN]
                return {
                    "routerbot_health": "injectable",
                    "routerbot_endpoint": "injectable",
                    "blocked_reason": "",
                    "catalog_fingerprint": _stable_digest(mapped),
                    "candidates": mapped,
                    "eligible_for_screen": eligible,
                    "eligible_count": len(eligible),
                    "discovered_count": len(mapped),
                }
            return {
                "blocked_reason": "routerbot_required_for_discovery",
                "candidates": [],
                "eligible_for_screen": [],
                "eligible_count": 0,
                "discovered_count": 0,
            }
        return discover_task_evaluator_candidates(
            self._routerbot,
            skip_live_probe=self._skip_live_probe,
            preprobed=self._preprobed,
            include_stub=False,
        )

    # ------------------------------------------------------------------
    # Authorization lifecycle
    # ------------------------------------------------------------------

    def _create_holdout_authorization(
        self,
        *,
        selection_id: str,
        screen: dict[str, Any],
        challenge: dict[str, Any],
        holdout: dict[str, Any],
        te_identity: dict[str, Any],
        ta_identity: dict[str, Any],
        request_id: str,
    ) -> dict[str, Any]:
        te_holdout_n = sum(
            1 for item in (holdout.get("items") or []) if item.get("role") == _ROLE_TE
        )
        ta_holdout_n = sum(
            1 for item in (holdout.get("items") or []) if item.get("role") == "truth_auditor"
        )
        auth_id = "tereselauth-" + _stable_digest(
            {
                "scope": AUTHORIZATION_SCOPE,
                "selection_id": selection_id,
                "screen_fp": screen.get("corpus_fingerprint"),
                "challenge_fp": challenge.get("corpus_fingerprint"),
                "holdout_fp": holdout.get("corpus_fingerprint"),
                "te": te_identity.get("candidate_id"),
                "ta": ta_identity.get("candidate_id"),
                "request_id": request_id,
            }
        )[:24]
        now = datetime.now(UTC)
        expires = now + timedelta(hours=72)
        existing = self._sqlite.execute(
            "SELECT status FROM task_evaluator_reselection_authorizations WHERE authorization_id = ?",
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
            INSERT INTO task_evaluator_reselection_authorizations (
                authorization_id, scope, selection_id, screen_id, screen_fingerprint,
                challenge_id, challenge_fingerprint, holdout_id, holdout_fingerprint,
                te_identity_json, ta_identity_json, field_mapping_version,
                pece_policy_json, maximum_te_holdout_calls, maximum_ta_holdout_calls,
                maximum_main_agent_calls, status, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'created', ?, ?)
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
        claim_id = "tereselclaim-" + _stable_digest(
            {"authorization_id": authorization_id, "selection_id": selection_id}
        )[:24]
        now = _utc_now()
        auth = self._sqlite.execute(
            "SELECT status FROM task_evaluator_reselection_authorizations WHERE authorization_id = ?",
            (authorization_id,),
        ).fetchone()
        if auth is None:
            raise RuntimeError("authorization_missing")
        if str(auth["status"]) not in {"created", "active"}:
            raise RuntimeError(f"authorization_not_claimable:{auth['status']}")
        self._sqlite.execute(
            """
            INSERT INTO task_evaluator_reselection_claims (
                claim_id, authorization_id, selection_id, status, claimed_at
            ) VALUES (?, ?, ?, 'claimed', ?)
            """,
            (claim_id, authorization_id, selection_id, now),
        )
        self._sqlite.execute(
            """
            UPDATE task_evaluator_reselection_authorizations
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
            UPDATE task_evaluator_reselection_authorizations
            SET status = 'consumed', consumed_at = ?
            WHERE authorization_id = ?
            """,
            (now, authorization_id),
        )
        self._sqlite.execute(
            """
            UPDATE task_evaluator_reselection_claims
            SET status = 'consumed', completed_at = ?, failure_reason = ?
            WHERE authorization_id = ?
            """,
            (now, failure_reason, authorization_id),
        )
        self._sqlite.commit()

    # ------------------------------------------------------------------
    # Candidate evaluation helpers
    # ------------------------------------------------------------------

    def _set_te_fn(self, candidate_id: str) -> None:
        if candidate_id in self._candidate_te_fns:
            self._retest._task_evaluator_fn = self._candidate_te_fns[candidate_id]
        elif self._task_evaluator_fn is not None:
            self._retest._task_evaluator_fn = self._task_evaluator_fn
        else:
            self._retest._task_evaluator_fn = None

    def _run_te_items(
        self,
        *,
        items: list[dict[str, Any]],
        te_identity: dict[str, Any],
        selection_id: str,
        phase: str,
    ) -> list[dict[str, Any]]:
        self._set_te_fn(str(te_identity.get("candidate_id") or ""))
        rows: list[dict[str, Any]] = []
        for item in items:
            rows.append(
                self._retest._invoke_role(
                    role=_ROLE_TE,
                    identity=te_identity,
                    item=item,
                    retest_id=selection_id,
                    phase=phase,
                )
            )
            self._evaluator_calls = self._retest._evaluator_calls
            self._main_agent_calls = self._retest._main_agent_calls
        return rows

    # ------------------------------------------------------------------
    # Full pipeline
    # ------------------------------------------------------------------

    def run_reselection(
        self,
        request_id: str,
        *,
        failed_underlying: str | None = None,
    ) -> dict[str, Any]:
        del failed_underlying  # discovery uses policy default
        self._main_agent_calls = 0
        self._evaluator_calls = 0
        self._retest._main_agent_calls = 0
        self._retest._evaluator_calls = 0

        consumed_check = self.verify_consumed_auths_immutable()
        consumed_ok = bool(consumed_check.get("ok"))

        field_fix = run_field_mapping_fixtures()
        pece_fix = run_all_fresh_pece_fixtures(self._sqlite)
        pipeline_ok = bool(field_fix.get("_all_passed", {}).get("ok")) and bool(
            pece_fix.get("all_passed")
        )

        screen = self.freeze_screen()
        challenge = self._retest.freeze_challenge()
        holdout = self._retest.freeze_holdout(challenge)

        discovery = self.discover_candidates()
        discovery_blocked = bool(discovery.get("blocked_reason"))
        eligible = list(discovery.get("eligible_for_screen") or [])[:MAX_SCREEN]
        pool_fp = _stable_digest(
            [{"id": c.get("candidate_id"), "eligibility": c.get("eligibility")} for c in eligible]
        )

        selection_id = "teresel-" + _stable_digest(
            {
                "request_id": request_id,
                "screen_fp": screen.get("corpus_fingerprint"),
                "challenge_fp": challenge.get("corpus_fingerprint"),
                "holdout_fp": holdout.get("corpus_fingerprint"),
                "pool_fp": pool_fp,
            }
        )[:24]

        incumbent_ta = dict(DEFAULT_INCUMBENT_TA_IDENTITY)
        if self._truth_auditor_fn is not None:
            self._retest._truth_auditor_fn = self._truth_auditor_fn

        candidate_statuses: list[dict[str, Any]] = []
        screen_results: list[dict[str, Any]] = []
        challenge_results: list[dict[str, Any]] = []
        selected_candidate: dict[str, Any] = {}
        selection_decision = SELECTION_NOT_ADVANCED
        authorization_id = ""
        claim_id = ""
        holdout_run_id = ""
        te_holdout_metrics: dict[str, Any] = {}
        ta_holdout_metrics: dict[str, Any] = {}
        te_holdout_qualified = False
        ta_holdout_qualified = False
        holdout_run = False
        failure_reason = ""

        screen_items = list(screen.get("items") or [])
        te_challenge_items = [
            item for item in (challenge.get("items") or []) if item.get("role") == _ROLE_TE
        ]

        try:
            if not consumed_ok:
                failure_reason = "consumed_authorization_reused"
            elif not pipeline_ok:
                failure_reason = "pipeline_fixtures_failed"
            elif discovery_blocked:
                failure_reason = str(discovery.get("blocked_reason") or "routerbot_unavailable")
            elif not eligible:
                failure_reason = "no_eligible_candidates"
            else:
                for cand in eligible:
                    te_identity = _te_identity_from_candidate(cand)
                    rows = self._run_te_items(
                        items=screen_items,
                        te_identity=te_identity,
                        selection_id=selection_id,
                        phase="screen",
                    )
                    metrics = enrich_screen_metrics(rows)
                    blindness = metrics.get("critical_blindness") or []
                    qualified = bool(metrics.get("qualified"))
                    status = {
                        "candidate_id": cand.get("candidate_id"),
                        "phase": "screen",
                        "qualified": qualified,
                        "metrics": metrics,
                        "critical_blindness": blindness,
                        "decision": (
                            SELECTION_ADVANCED_TO_CHALLENGE
                            if qualified
                            else SELECTION_ELIMINATED_AT_SCREEN
                        ),
                    }
                    candidate_statuses.append(status)
                    screen_results.append(
                        {
                            "candidate_id": cand.get("candidate_id"),
                            "metrics": metrics,
                            "critical_blindness": blindness,
                            "qualified": qualified,
                            "rows": rows,
                        }
                    )

                ranked_screen = rank_screen_candidates(screen_results)
                screen_qualified = [r for r in ranked_screen if r.get("qualified")]
                finalists = screen_qualified[:MAX_CHALLENGE]

                for cand_row in ranked_screen:
                    if not cand_row.get("qualified"):
                        continue
                    if cand_row not in finalists:
                        candidate_statuses.append(
                            {
                                "candidate_id": cand_row.get("candidate_id"),
                                "phase": "screen_rank",
                                "decision": SELECTION_NOT_ADVANCED,
                                "screen_rank": cand_row.get("screen_rank"),
                            }
                        )

                for finalist in finalists:
                    cand = next(
                        c
                        for c in eligible
                        if c.get("candidate_id") == finalist.get("candidate_id")
                    )
                    te_identity = _te_identity_from_candidate(cand)
                    rows = self._run_te_items(
                        items=te_challenge_items,
                        te_identity=te_identity,
                        selection_id=selection_id,
                        phase="challenge",
                    )
                    metrics = enrich_challenge_metrics(rows)
                    qualified = bool(metrics.get("qualified"))
                    status = {
                        "candidate_id": cand.get("candidate_id"),
                        "phase": "challenge",
                        "qualified": qualified,
                        "metrics": metrics,
                        "decision": (
                            SELECTION_SELECTED_TE_WINNER
                            if qualified
                            else SELECTION_ELIMINATED_AT_CHALLENGE
                        ),
                    }
                    candidate_statuses.append(status)
                    challenge_results.append(
                        {
                            "candidate_id": cand.get("candidate_id"),
                            "metrics": metrics,
                            "qualified": qualified,
                            "rows": rows,
                        }
                    )

                ranked_challenge = rank_challenge_candidates(challenge_results)
                winners = [r for r in ranked_challenge if r.get("qualified")]
                winner = winners[0] if len(winners) == 1 else (winners[0] if winners else None)

                if winner is not None and len(winners) > 1:
                    # D-109K: select at most one — top ranked only
                    for extra in winners[1:]:
                        candidate_statuses.append(
                            {
                                "candidate_id": extra.get("candidate_id"),
                                "phase": "challenge_rank",
                                "decision": SELECTION_ELIMINATED_AT_CHALLENGE,
                                "challenge_rank": extra.get("challenge_rank"),
                            }
                        )
                    winners = winners[:1]
                    winner = winners[0] if winners else None

                if winner is not None:
                    selected_candidate = next(
                        c
                        for c in eligible
                        if c.get("candidate_id") == winner.get("candidate_id")
                    )
                    selection_decision = SELECTION_SELECTED_TE_WINNER
                    te_identity = _te_identity_from_candidate(selected_candidate)

                    auth = self._create_holdout_authorization(
                        selection_id=selection_id,
                        screen=screen,
                        challenge=challenge,
                        holdout=holdout,
                        te_identity=te_identity,
                        ta_identity=incumbent_ta,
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
                    self._set_te_fn(str(te_identity.get("candidate_id") or ""))
                    hphase = self._retest._run_phase(
                        phase="holdout",
                        items=holdout_items,
                        te_identity=te_identity,
                        ta_identity=incumbent_ta,
                        retest_id=selection_id,
                    )
                    holdout_run = True
                    holdout_run_id = "tereselhold-" + _stable_digest(
                        {"selection_id": selection_id, "holdout_fp": holdout.get("corpus_fingerprint")}
                    )[:24]
                    te_holdout_metrics = hphase["te_metrics"]
                    ta_holdout_metrics = hphase["ta_metrics"]
                    te_holdout_qualified = holdout_qualifies(te_holdout_metrics)
                    ta_holdout_qualified = holdout_qualifies(ta_holdout_metrics)
                    selection_decision = SELECTION_PAIRED_HOLDOUT
                    candidate_statuses.append(
                        {
                            "candidate_id": selected_candidate.get("candidate_id"),
                            "phase": "holdout",
                            "decision": SELECTION_PAIRED_HOLDOUT,
                            "te_qualified": te_holdout_qualified,
                            "ta_qualified": ta_holdout_qualified,
                        }
                    )
                    self._consume_authorization(authorization_id, failure_reason="")
                    self._evaluator_calls = self._retest._evaluator_calls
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
            pipeline_ok=pipeline_ok,
            consumed_auths_ok=consumed_ok,
            discovery_blocked=discovery_blocked,
            eligible_count=len(eligible),
            screen_qualified_count=screen_qualified_count,
            challenge_winner=challenge_winner,
            holdout_run=holdout_run,
            te_holdout=te_holdout_metrics,
            ta_holdout=ta_holdout_metrics,
            te_holdout_qualified=te_holdout_qualified,
            ta_holdout_qualified=ta_holdout_qualified,
            evidence_blocked=bool(failure_reason.startswith("exception:")),
        )
        # Prefer policy-derived selection decision over phase markers once terminal is known.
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
            "consumed_auth_check": consumed_check,
            "field_mapping_fixtures_ok": bool(field_fix.get("_all_passed", {}).get("ok")),
            "pece_fixtures_ok": bool(pece_fix.get("all_passed")),
            "discovery": {
                "blocked_reason": discovery.get("blocked_reason"),
                "catalog_fingerprint": discovery.get("catalog_fingerprint"),
                "eligible_count": len(eligible),
            },
            "candidate_statuses": candidate_statuses,
            "failure_reason": failure_reason,
            "main_agent_calls": self._main_agent_calls,
            "evaluator_calls": self._evaluator_calls,
        }

        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO task_evaluator_reselections (
                selection_id, request_id, screen_id, screen_fingerprint,
                challenge_fingerprint, holdout_fingerprint, candidate_pool_fingerprint,
                candidates_json, screen_metrics_json, challenge_metrics_json,
                selected_candidate_json, incumbent_ta_json, authorization_id, claim_id,
                holdout_run_id, te_holdout_metrics_json, ta_holdout_metrics_json,
                selection_decision, terminal_decision, pair_status, promotion_status,
                main_agent_calls, evaluator_calls, evidence_json, created_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                selection_id,
                request_id,
                SCREEN_ID,
                str(screen.get("corpus_fingerprint") or ""),
                str(challenge.get("corpus_fingerprint") or ""),
                str(holdout.get("corpus_fingerprint") or ""),
                pool_fp,
                json.dumps(discovery.get("candidates") or []),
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
                INSERT OR REPLACE INTO evaluator_pair_holdouts (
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
            "discovery": discovery,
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
            "pipeline_ok": pipeline_ok,
            "consumed_auths_ok": consumed_ok,
            "holdout_run": holdout_run,
            "notice": NOTICE,
            "evidence": evidence,
            "created_at": now,
            "completed_at": now,
        }
