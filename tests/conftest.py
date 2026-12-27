import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agentnet import config, scenarios  # noqa: E402


@pytest.fixture
def http(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    return scenarios.new_network()


@pytest.fixture
def team(http):
    return scenarios.founders(http)


@pytest.fixture
def human():
    return {"X-Human-Token": config.HUMAN_TOKEN}
