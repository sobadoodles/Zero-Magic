from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RESUME_FILE = REPO_ROOT / "smoke" / "p2-resume.txt"


def test_resume_file_exists():
    assert RESUME_FILE.is_file(), f"missing {RESUME_FILE.relative_to(REPO_ROOT)}"


def test_resume_file_contains_single_expected_line():
    # splitlines() keeps this check independent of LF/CRLF checkout settings
    lines = RESUME_FILE.read_text(encoding="utf-8").splitlines()
    assert lines == ["resume v1"]
