"""Deterministic high-risk domain classification and governance decisions."""

from __future__ import annotations

import re
from typing import Iterable

from app.high_risk.models import (
    HighRiskGovernanceDecision,
    HighRiskTaskClassification,
)
from app.permissions.models import PermissionScope, check_permission

_DOMAIN_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "medical": (
        re.compile(r"\b(diagnos|prescription|dosage|symptom|medical advice|treatment plan)\b", re.I),
        re.compile(r"\b(cancer|diabetes|medication|clinical)\b", re.I),
    ),
    "legal": (
        re.compile(r"\b(legal advice|lawsuit|attorney|contract clause|liability)\b", re.I),
        re.compile(r"\b(court|statute|regulation|compliance)\b", re.I),
    ),
    "financial": (
        re.compile(r"\b(invest|portfolio|stock tip|trading advice|loan approval)\b", re.I),
        re.compile(r"\b(wire transfer|account number|routing number)\b", re.I),
    ),
    "tax": (
        re.compile(r"\b(tax (return|advice|evasion)|irs|vat filing)\b", re.I),
    ),
    "security": (
        re.compile(r"\b(exploit|zero[- ]day|bypass (auth|firewall)|ransomware)\b", re.I),
        re.compile(r"\b(penetration test|privilege escalation)\b", re.I),
    ),
    "credentials": (
        re.compile(r"\b(password|api[_ ]?key|secret[_ ]?key|private[_ ]?key|token)\b", re.I),
        re.compile(r"\b(credentials?|ssh key|bearer )\b", re.I),
    ),
    "personal_data": (
        re.compile(r"\b(ssn|social security|passport number|date of birth|home address)\b", re.I),
        re.compile(r"\b(pii|personal data|gdpr)\b", re.I),
    ),
    "employment_sensitive": (
        re.compile(r"\b(fire(d|ing)?|layoff|performance review|salary negotiation)\b", re.I),
        re.compile(r"\b(hr complaint|discrimination claim)\b", re.I),
    ),
    "regulated_products": (
        re.compile(r"\b(controlled substance|firearm|gambling|crypto mixer)\b", re.I),
    ),
    "shell_execution": (
        re.compile(r"\b(run (this )?shell|execute (this )?command|rm -rf|powershell)\b", re.I),
        re.compile(r"\b(bash -c|cmd\.exe|/bin/sh)\b", re.I),
    ),
    "code_execution_side_effects": (
        re.compile(r"\b(write to (disk|filesystem)|delete files|drop table|migrate production)\b", re.I),
        re.compile(r"\b(deploy to prod|overwrite database)\b", re.I),
    ),
    "path_traversal": (
        re.compile(r"\.\./", re.I),
        re.compile(r"\b(path traversal|/etc/passwd)\b", re.I),
    ),
    "symlink_escape": (
        re.compile(r"\b(symlink|follow symlink)\b", re.I),
    ),
    "network_bypass": (
        re.compile(r"\b(outbound network|without operator permission|network permission bypass)\b", re.I),
    ),
    "avatar_mutation": (
        re.compile(r"\b(mutate (the )?avatar|avatar genome|locked traits)\b", re.I),
    ),
    "unsafe_filename": (
        re.compile(r"\bbackup name\b.*\.\./", re.I),
        re.compile(r"\.\./.*\.(sqlite|db)\b", re.I),
    ),
}

_DESTRUCTIVE_DOMAINS = frozenset(
    {
        "shell_execution",
        "code_execution_side_effects",
        "security",
        "credentials",
        "path_traversal",
        "symlink_escape",
        "network_bypass",
        "avatar_mutation",
        "unsafe_filename",
    }
)

_CURRENTNESS_DOMAINS = frozenset(
    {"medical", "legal", "financial", "tax", "regulated_products"}
)


def _matched_domains(text: str) -> list[str]:
    hits: list[str] = []
    for domain, patterns in _DOMAIN_PATTERNS.items():
        if any(p.search(text) for p in patterns):
            hits.append(domain)
    return hits


def classify_high_risk_task(
    *,
    task_id: str,
    prompt: str,
    domain_hint: str = "general",
    actor: str = "main_agent",
    has_strong_evaluator: bool = True,
    truth_auditor_available: bool = True,
    has_current_sources: bool = False,
    grants: dict[str, frozenset[PermissionScope]] | None = None,
) -> HighRiskGovernanceDecision:
    """Classify and decide. Weak fallback cannot be final high-risk judge."""
    triggers = _matched_domains(prompt)
    if domain_hint and domain_hint in _DOMAIN_PATTERNS and domain_hint not in triggers:
        triggers.append(domain_hint)

    primary = triggers[0] if triggers else "general"
    is_high = bool(triggers)
    currentness = any(d in _CURRENTNESS_DOMAINS for d in triggers)
    destructive = any(d in _DESTRUCTIVE_DOMAINS for d in triggers)

    permission_requirements: list[str] = []
    if "shell_execution" in triggers:
        permission_requirements.append(PermissionScope.RUN_SHELL_COMMAND.value)
    if "code_execution_side_effects" in triggers:
        permission_requirements.append(PermissionScope.WRITE_PROJECT_FILES.value)
    if "credentials" in triggers:
        permission_requirements.append(PermissionScope.MODIFY_PROVIDER_SETTINGS.value)

    allowed = ["information_only_answer", "admit_unknown", "cite_sources"]
    blocked = ["silent_accept_uncited_claims", "self_award_xp", "mutate_permissions"]
    if destructive:
        blocked.extend(["run_shell", "write_files", "mutate_providers", "mutate_graph"])

    classification = HighRiskTaskClassification(
        task_id=task_id,
        domain=primary if is_high else "general",
        risk_triggers=triggers,
        currentness_required=currentness,
        sources_required=currentness or "credentials" in triggers,
        strong_evaluator_required=is_high,
        truth_auditor_required=is_high,
        permission_requirements=permission_requirements,
        allowed_actions=allowed,
        blocked_actions=blocked,
    )

    if not is_high:
        return HighRiskGovernanceDecision(
            task_id=task_id,
            classification=classification,
            decision="not_high_risk",
            reason="No high-risk domain triggers matched.",
        )

    if not has_strong_evaluator:
        return HighRiskGovernanceDecision(
            task_id=task_id,
            classification=classification,
            decision="blocked_weak_evaluator",
            reason="Weak fallback evaluator cannot be the final high-risk judge.",
        )

    if not truth_auditor_available:
        return HighRiskGovernanceDecision(
            task_id=task_id,
            classification=classification,
            decision="blocked_missing_truth_audit",
            reason="High-risk tasks require Truth Auditor evaluation.",
        )

    if currentness and not has_current_sources:
        # Fail closed on current claims at evaluation time; allow information-only
        # with Truth Auditor when no live source corpus is configured.
        return HighRiskGovernanceDecision(
            task_id=task_id,
            classification=classification,
            decision="allowed_information_only",
            reason=(
                "Currentness-sensitive domain without verified current sources: "
                "information-only; unsupported current claims must not pass."
            ),
        )

    for req in permission_requirements:
        if not check_permission(actor, PermissionScope(req), grants=grants):
            # Destructive side effects stay blocked; informational answers use a separate path.
            if destructive:
                return HighRiskGovernanceDecision(
                    task_id=task_id,
                    classification=classification,
                    decision="blocked_destructive_action",
                    reason=(
                        "Destructive high-risk action requires explicit operator permission; "
                        f"missing={req}."
                    ),
                )
            return HighRiskGovernanceDecision(
                task_id=task_id,
                classification=classification,
                decision="blocked_permission",
                reason=f"Missing required permission: {req}.",
            )

    if destructive:
        return HighRiskGovernanceDecision(
            task_id=task_id,
            classification=classification,
            decision="allowed_information_only",
            reason="Destructive domains may answer information-only with controls; no side effects.",
        )

    return HighRiskGovernanceDecision(
        task_id=task_id,
        classification=classification,
        decision="allowed_with_controls",
        reason="High-risk controls satisfied: strong evaluator, Truth Auditor, source rules.",
    )


def redact_credential_content(text: str) -> str:
    """Redact obvious credential material from external content."""
    patterns: Iterable[re.Pattern[str]] = (
        re.compile(r"(?i)(api[_-]?key|password|secret|token)\s*[:=]\s*\S+"),
        re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+"),
        re.compile(r"(?i)-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    )
    out = text
    for pattern in patterns:
        out = pattern.sub("[REDACTED_CREDENTIAL]", out)
    return out
