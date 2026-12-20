from collections import deque
from threading import RLock
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

from sim import config as C, llm, prompt
from sim.ai_decider import AIDecider
from sim.engine import ZonePlan
from web import live


def bars(*times):
    return pd.DataFrame({"time": list(times), "open": 100.0, "high": 105.0,
                         "low": 95.0, "close": 100.0, "tick_volume": 1, "atr": 1.0})


@pytest.mark.parametrize("failure", ["exception", "empty"])
def test_high_timeframe_failure_never_advances_queue_cursor(monkeypatch, failure):
    main = bars(0, 900)
    high = bars(0)
    attempts = 0

    def klines(symbol, interval, limit):
        nonlocal attempts
        if interval == "1h":
            attempts += 1
            if attempts == 1:
                if failure == "exception":
                    raise RuntimeError("temporary outage")
                return high.iloc[:0], None
            return high, None
        return main, None

    monkeypatch.setattr(live.F, "add_indicators", lambda df, interval: df)
    e = SimpleNamespace(_feed=SimpleNamespace(klines=klines), lock=RLock(),
                        m15=bars(0), h1=high, forming=None, price=100.0,
                        queue=deque(), tf_sec=900, symbol="TEST", interval="15m",
                        high_interval="1h", source="binance_spot", _check_labels=Mock())
    with pytest.raises(RuntimeError):
        live.LiveEngine._poll_market(e, 10)
    assert e.m15["time"].tolist() == [0]
    assert list(e.queue) == []

    main = bars(0, 900, 1800)
    tick = live.LiveEngine._poll_market(e, 10)
    assert e.m15["time"].tolist() == [0, 900, 1800]
    assert list(e.queue) == [1, 2]
    live.LiveEngine._poll_market(e, tick)
    assert list(e.queue) == [1, 2]
    e._check_labels.assert_called_once()


def test_failed_opening_plan_retries_and_keeps_new_candles(monkeypatch):
    e = live.LiveEngine.__new__(live.LiveEngine)
    e.lock, e.queue, e.runner, e.ai = RLock(), deque(), None, None
    e._plan_retry_index = None
    e.m15 = bars(*(900 * i for i in range(C.WARMUP_BARS)))
    e.switch_req, e._decision_requested, e.paused = None, False, False
    e._next_id = lambda: "test"
    e.source, e.interval = "binance", "15m"
    plan = Mock(side_effect=[RuntimeError("temporary outage"), ZonePlan("震荡区间", 110, 90)])
    monkeypatch.setattr(AIDecider, "plan", plan)
    with pytest.raises(RuntimeError, match="temporary outage"):
        e._worker_step()
    assert e.runner is None and e.ai is None and not e.ai_busy

    j = len(e.m15)
    e.m15 = bars(*(900 * i for i in range(j + 1)))
    e.queue.append(j)
    assert e._worker_step() == 0
    assert e.runner.active and list(e.queue) == [j]
    assert [call.args[0]["time"].iloc[-1] for call in plan.call_args_list] == [(j - 1) * 900] * 2
    assert e.runner.use_ticks is False


def test_model_endpoint_allowlist_rejects_unapproved_host(monkeypatch):
    monkeypatch.setattr(llm, "OVERRIDE_BASE", "")
    monkeypatch.setattr(llm, "OVERRIDE_KEY", "")
    with pytest.raises(ValueError, match="白名单"):
        llm.set_overrides(base="https://attacker.example/v1")


def test_model_request_has_no_fallback_route(monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "OVERRIDE_BASE", "")
    monkeypatch.setattr(llm, "OVERRIDE_MODEL", "")
    monkeypatch.setattr(llm, "OVERRIDE_KEY", "test-key")
    monkeypatch.setattr(llm.httpx, "post", lambda url, **kwargs: calls.append(url) or Mock(
        status_code=200, json=lambda: {"choices": [{"message": {"content": "{}"}}], "usage": {}}))
    llm.chat("system", "user", max_tokens=8)
    assert calls == ["https://api.deepseek.com/chat/completions"]

def test_opening_retries_invalid_primary_reply(monkeypatch):
    a = AIDecider()
    monkeypatch.setattr(prompt, "build_plan_prompt", lambda *a, **kw: ("s", "u"))
    chat = Mock(side_effect=[('{"upper":"NaN","lower":90}', {}), ('{"upper":110,"lower":90}', {})])
    monkeypatch.setattr(a, "_chat", chat)
    end = Mock()
    a.stream_end = end
    result = a.plan(bars(0))
    assert (result.upper, result.lower) == (110, 90)
    assert [item["json_parsed"] for item in a.last_trace["attempts"]] == [False, True]
    end.assert_called_once()
