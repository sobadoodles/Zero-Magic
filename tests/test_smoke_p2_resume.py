from pathlib import Path

SMOKE_DIR = Path(__file__).resolve().parent.parent / "smoke"
RESUME_FILE = SMOKE_DIR / "p2-resume.txt"
NOTES_FILE = SMOKE_DIR / "p2-resume-notes.txt"


def test_p2_resume_file_exists():
    assert RESUME_FILE.is_file(), f"missing {RESUME_FILE}"


def test_p2_resume_contains_single_expected_line():
    lines = RESUME_FILE.read_text(encoding="utf-8").splitlines()
    assert lines == ["resume v2"]


def test_p2_resume_notes_contains_single_expected_line():
    assert NOTES_FILE.is_file(), f"missing {NOTES_FILE}"
    lines = NOTES_FILE.read_text(encoding="utf-8").splitlines()
    assert lines == ["reviewed by human"]
