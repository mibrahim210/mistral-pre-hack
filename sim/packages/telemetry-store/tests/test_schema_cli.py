from pathlib import Path

import pytest
from telemetry_store import schema
from telemetry_store.cli import main

SQL_FILE = Path(__file__).resolve().parents[1] / "schema.sql"


def test_schema_sql_in_sync():
    assert SQL_FILE.read_text() == schema.schema_sql()
    for t in schema.TABLES:
        assert f"CREATE TABLE IF NOT EXISTS {t}" in schema.schema_sql()


def test_cli_schema(capsys):
    with pytest.raises(SystemExit) as e:
        main(["schema"])
    assert e.value.code == 0
    assert capsys.readouterr().out == schema.schema_sql()


def test_cli_check_unconfigured(capsys):
    with pytest.raises(SystemExit) as e:
        main(["check"])
    assert e.value.code != 0
    cap = capsys.readouterr()
    assert "memory" in cap.out and ".env" in cap.err


def test_cli_check_never_prints_password(capsys, monkeypatch):
    import clickhouse_connect

    class C:
        def command(self, sql):
            return "24.1"

        def close(self):
            pass

    monkeypatch.setattr(clickhouse_connect, "get_client", lambda **k: C())
    monkeypatch.setenv("CLICKHOUSE_HOST", "h.example")
    monkeypatch.setenv("CLICKHOUSE_PASSWORD", "topsecret")
    with pytest.raises(SystemExit) as e:
        main(["check"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    assert "h.example" in out and "24.1" in out and "topsecret" not in out
