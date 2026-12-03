"""Tests for M8c Item 5: non-blocking Mistral client warm-up in main.py."""
import asyncio
import logging
from types import SimpleNamespace

import pytest


@pytest.fixture
def main_mod():
    from app import main
    from app.config import get_settings
    try:
        yield main
    finally:
        get_settings.cache_clear()


def test_warmup_skips_in_stub_mode(monkeypatch, main_mod):
    main = main_mod
    called = []
    monkeypatch.setattr(main, "get_settings", lambda: SimpleNamespace(agent_mode="stub", mistral_api_key="k"))
    monkeypatch.setattr(main.agent, "_get_mistral_client", lambda key: called.append(key))
    asyncio.run(main._warmup_mistral("startup"))
    assert called == []


def test_warmup_calls_models_list_and_logs_duration(monkeypatch, caplog, main_mod):
    main = main_mod
    calls = []

    class FakeClient:
        models = SimpleNamespace(list=lambda: calls.append("models.list"))

    monkeypatch.setattr(main, "get_settings", lambda: SimpleNamespace(agent_mode="mistral", mistral_api_key="k"))
    monkeypatch.setattr(main.agent, "_get_mistral_client", lambda key: FakeClient())
    with caplog.at_level(logging.INFO, logger="forewarn"):
        asyncio.run(main._warmup_mistral("start_run"))
    assert calls == ["models.list"]
    assert any("mistral warmup (start_run) ok in" in r.message for r in caplog.records)


def test_warmup_never_raises_on_error(monkeypatch, caplog, main_mod):
    main = main_mod

    class BrokenClient:
        class models:
            @staticmethod
            def list():
                raise RuntimeError("network down")

    monkeypatch.setattr(main, "get_settings", lambda: SimpleNamespace(agent_mode="mistral", mistral_api_key="k"))
    monkeypatch.setattr(main.agent, "_get_mistral_client", lambda key: BrokenClient())
    with caplog.at_level(logging.WARNING, logger="forewarn"):
        asyncio.run(main._warmup_mistral("startup"))
    assert any("mistral warmup (startup) failed" in r.message for r in caplog.records)
