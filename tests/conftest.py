import os

import pytest

from earthdots.config import PRESETS, TRUTH_PATH
from earthdots.grid import Grid
from earthdots.store import Store

# Everything the backend reads from the environment: data locations, limits and provider keys.
ENVIRONMENT = {
    "EARTHDOTS_DATABASE", "EARTHDOTS_HOME", "EARTHDOTS_LIVE_POINT_LIMIT",
    "DASHSCOPE_API_KEY", "DASHSCOPE_BASE_URL", "TYPESAFE_API_KEY", "TYPESAFE_BASE_URL",
    "CUSTOM_API_KEY", "CUSTOM_BASE_URL",
    *(preset["key_env"] for preset in PRESETS if preset["key_env"]),
}


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    """Tests see only the variables they set, never the developer's shell or `.env` files."""
    before = set(os.environ)
    for name in ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)
    yield
    # load_dotenv and the command line write to os.environ directly; monkeypatch cannot undo those.
    for name in set(os.environ) - before:
        del os.environ[name]


@pytest.fixture(scope="session")
def grid():
    return Grid(TRUTH_PATH)


@pytest.fixture
def store(tmp_path):
    result = Store(tmp_path / "runs.sqlite3")
    yield result
    result.close()
