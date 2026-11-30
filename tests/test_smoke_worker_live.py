from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SMOKE_FILE = REPO_ROOT / "smoke" / "worker-live.txt"


def test_worker_live_file_exists():
    assert SMOKE_FILE.is_file(), f"missing {SMOKE_FILE}"


def test_worker_live_contains_expected_line():
    lines = SMOKE_FILE.read_text(encoding="utf-8").splitlines()
    assert lines == ["worker made this"]
