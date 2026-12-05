import pytest

ENV_VARS = [
    "CLICKHOUSE_HOST",
    "CLICKHOUSE_PORT",
    "CLICKHOUSE_USER",
    "CLICKHOUSE_PASSWORD",
    "CLICKHOUSE_DATABASE",
    "CLICKHOUSE_SECURE",
    "SIM_FORCE_MEMORY_STORE",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    """No test may see a real .env or real credentials."""
    for v in ENV_VARS:
        monkeypatch.delenv(v, raising=False)
    monkeypatch.chdir(tmp_path)
