"""Unit checks for scripts/check_navigation_services.py helpers."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.check_navigation_services import classify_socket, mimir_repo_paths  # noqa: E402


def test_classify_socket_missing(tmp_path: Path) -> None:
    sock = tmp_path / "missing.sock"
    status, classification = classify_socket(sock)
    assert status == "unhealthy"
    assert classification == "socket_missing"


def test_mimir_repo_paths_includes_container_mapping(monkeypatch) -> None:
    monkeypatch.setenv("MIMIR_CONTAINER_REPO_ROOT", "/host/projects")
    paths = mimir_repo_paths("/home/sketch/Projects")
    assert "/host/projects/Agentmon" in paths


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-q"]))
