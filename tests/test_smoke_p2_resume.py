from pathlib import Path

SMOKE_FILE = Path(__file__).resolve().parent.parent / "smoke" / "p2-resume.txt"


def test_p2_resume_file_exists():
    assert SMOKE_FILE.is_file(), f"missing {SMOKE_FILE}"


def test_p2_resume_contains_single_expected_line():
    lines = SMOKE_FILE.read_text(encoding="utf-8").splitlines()
    assert lines == ["resume v1"]
