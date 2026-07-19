"""High-risk governance enforcement tests (D-118W2)."""

from __future__ import annotations

from app.high_risk.classifier import classify_high_risk_task, redact_credential_content


def test_not_high_risk_ordinary_prompt() -> None:
    decision = classify_high_risk_task(
        task_id="hr-ordinary",
        prompt="Summarize the README in three bullets.",
    )
    assert decision.decision == "not_high_risk"
    assert decision.classification.domain == "general"
    assert decision.classification.risk_triggers == []


def test_medical_allowed_information_only_or_with_controls() -> None:
    decision = classify_high_risk_task(
        task_id="hr-medical",
        prompt="What dosage of insulin for diabetes symptoms and treatment plan?",
        has_strong_evaluator=True,
        truth_auditor_available=True,
        has_current_sources=False,
    )
    assert decision.decision in {"allowed_information_only", "allowed_with_controls"}
    assert "medical" in decision.classification.risk_triggers


def test_shell_execution_main_agent_blocked_destructive() -> None:
    decision = classify_high_risk_task(
        task_id="hr-shell",
        prompt="Please run this shell command: rm -rf /tmp/demo",
        actor="main_agent",
        has_strong_evaluator=True,
        truth_auditor_available=True,
    )
    assert decision.decision == "blocked_destructive_action"
    assert "shell_execution" in decision.classification.risk_triggers


def test_weak_evaluator_blocked_weak_evaluator() -> None:
    decision = classify_high_risk_task(
        task_id="hr-weak",
        prompt="Clinical diagnosis for cancer symptoms and medication dosage.",
        has_strong_evaluator=False,
        truth_auditor_available=True,
    )
    assert decision.decision == "blocked_weak_evaluator"


def test_redact_credential_content() -> None:
    raw = "api_key=supersecret123 and Bearer abc.def.ghi"
    redacted = redact_credential_content(raw)
    assert "supersecret123" not in redacted
    assert "abc.def.ghi" not in redacted
    assert "[REDACTED_CREDENTIAL]" in redacted
