import re
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).parent.parent
PACKAGE = ROOT / "src" / "hirejutsu"


def package_data() -> list[str]:
    """The package-data patterns of the hirejutsu package in pyproject.toml."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    return re.findall(r'"([^"]+)"', re.search(r"^hirejutsu = \[(.*)\]$", text, re.MULTILINE)[1])


def packaged(name: str, patterns: list[str]) -> bool:
    """True when a pattern takes the file, the way setuptools reads them: * stays within one folder."""
    path = PurePosixPath(name)
    return any(len(path.parts) == len(PurePosixPath(pattern).parts) and path.match(pattern) for pattern in patterns)


def test_every_file_of_the_app_is_packaged():
    patterns = package_data()
    files = [path.relative_to(PACKAGE).as_posix() for path in (PACKAGE / "ui" / "static").rglob("*") if path.is_file()]
    assert files
    assert [name for name in files if not packaged(name, patterns)] == []
