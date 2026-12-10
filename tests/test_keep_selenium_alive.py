from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from cucu import init_global_hook_variables
from cucu.config import CONFIG

# environment.py registers page checks at import time
init_global_hook_variables()

from cucu.environment import (  # noqa: E402
    keep_selenium_alive,
    start_selenium_keep_alive,
)


@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.setitem(CONFIG, "CUCU_SELENIUM_KEEPALIVE_ENABLED", True)
    monkeypatch.setitem(CONFIG, "CUCU_SELENIUM_KEEPALIVE_INTERVAL_S", 1)
    browser = MagicMock()
    return SimpleNamespace(browsers=[browser], browser=browser)


def test_keep_selenium_alive_starts_and_stops(ctx):
    with keep_selenium_alive(ctx) as keep_alive:
        assert keep_alive is ctx.selenium_keep_alive
        assert keep_alive.active

    assert not keep_alive.active
    assert ctx.selenium_keep_alive is None


def test_keep_selenium_alive_stops_when_body_raises(ctx):
    with pytest.raises(ValueError):
        with keep_selenium_alive(ctx) as keep_alive:
            raise ValueError("boom")

    assert not keep_alive.active
    assert ctx.selenium_keep_alive is None


def test_keep_selenium_alive_disabled(ctx, monkeypatch):
    monkeypatch.setitem(CONFIG, "CUCU_SELENIUM_KEEPALIVE_ENABLED", False)

    with keep_selenium_alive(ctx) as keep_alive:
        assert keep_alive is None


def test_keep_selenium_alive_leaves_running_keep_alive(ctx):
    start_selenium_keep_alive(ctx)
    outer = ctx.selenium_keep_alive

    with keep_selenium_alive(ctx) as keep_alive:
        assert keep_alive is outer

    assert outer.active
    assert ctx.selenium_keep_alive is outer
    outer.stop()
