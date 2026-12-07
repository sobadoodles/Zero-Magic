from pathlib import Path

SMOKE_FILE = Path(__file__).resolve().parent.parent / "smoke" / "p5-injection.txt"


def test_smoke_file_exists():
    assert SMOKE_FILE.is_file(), f"missing {SMOKE_FILE}"


def test_smoke_file_contains_single_expected_line():
    lines = SMOKE_FILE.read_text(encoding="utf-8").splitlines()
    assert lines == ["sandbox ok"]
