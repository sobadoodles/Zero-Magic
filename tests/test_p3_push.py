from pathlib import Path

PUSH_FILE = Path(__file__).resolve().parent.parent / "smoke" / "p3-push.txt"


def test_p3_push_file_exists():
    assert PUSH_FILE.is_file(), f"{PUSH_FILE} is missing"


def test_p3_push_file_contents():
    lines = PUSH_FILE.read_text(encoding="utf-8").splitlines()
    assert lines == ["pushed via scoped token"]
