import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "example"


@pytest.fixture
def demo(tmp_path: Path) -> Path:
    """A throwaway copy of the demo app, with no generated files."""
    dst = tmp_path / "app"
    shutil.copytree(EXAMPLE, dst, ignore=shutil.ignore_patterns(
        ".nightqa", "integration_test", "build", ".dart_tool", "linux", "android", "ios",
        "macos", "windows", "web"))
    return dst
