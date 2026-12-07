from pathlib import Path

import pytest

from brain.service import Brain

DEMO_DATA = Path(__file__).resolve().parents[1] / "demo-data"


@pytest.fixture
def brain(tmp_path: Path) -> Brain:
    return Brain(tmp_path / "data", DEMO_DATA)


def shared_files(brain: Brain) -> list[Path]:
    """Everything outside wiki/private: i.e. anything another person could read."""
    wiki = brain.store.home / "wiki"
    return [p for p in wiki.rglob("*.md") if p.parent.name != "private"]
