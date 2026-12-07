from pathlib import Path

SMOKE_FILE = Path(__file__).resolve().parent.parent / "smoke" / "ui-launch.txt"


def test_ui_launch_smoke_file_exists():
    assert SMOKE_FILE.is_file(), f"missing smoke file: {SMOKE_FILE}"


def test_ui_launch_smoke_file_has_expected_line():
    lines = SMOKE_FILE.read_text(encoding="utf-8").splitlines()
    assert lines == ["ui launch ok"], f"unexpected content: {lines!r}"
