from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RESUME_FILE = REPO_ROOT / "smoke" / "p2-resume.txt"
NOTES_FILE = REPO_ROOT / "smoke" / "p2-resume-notes.txt"

# splitlines() keeps these checks independent of LF/CRLF checkout settings
EXPECTED_LINES = {
    RESUME_FILE: ["resume v2"],
    NOTES_FILE: ["reviewed by human"],
}


def test_files_exist():
    for path in EXPECTED_LINES:
        assert path.is_file(), f"missing {path.relative_to(REPO_ROOT)}"


def test_files_contain_expected_single_line():
    for path, expected in EXPECTED_LINES.items():
        assert path.read_text(encoding="utf-8").splitlines() == expected
