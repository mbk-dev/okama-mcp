"""Prepare the repository-local directory for pytest's temporary fixtures."""

import pytest


def pytest_configure(config: pytest.Config) -> None:
    """Allow the configured tmp/pytest base to work in a fresh checkout."""
    (config.rootpath / "tmp").mkdir(exist_ok=True)


@pytest.fixture(autouse=True)
def limit_frontier_workers(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Avoid concurrent all-core joblib pools in pytest and local integration servers."""
    if request.node.get_closest_marker("integration"):
        monkeypatch.setenv("OKAMA_N_JOBS", "1")
