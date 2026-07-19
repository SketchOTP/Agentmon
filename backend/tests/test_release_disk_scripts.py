"""Release disk capacity script smoke test (D-118W2)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "check_release_disk_capacity.py"


def test_check_release_disk_capacity_min_zero_exits_zero() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--min-gb", "0"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout
