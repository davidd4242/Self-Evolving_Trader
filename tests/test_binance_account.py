from web import binance_account as account
from web import binance_orders as orders


def test_account_adapter_is_read_only(monkeypatch):
    assert not hasattr(account, "place_order")
    assert not hasattr(account, "cancel_order")
    monkeypatch.setenv("BINANCE_API_KEY", "key")
    monkeypatch.setenv("BINANCE_API_SECRET", "secret")
    assert account.configured()


def test_signed_request_does_not_use_order_endpoint(monkeypatch):
    calls = []

    class Response:
        status_code = 200
        def json(self):
            return {"accountType": "SPOT", "balances": []}

    monkeypatch.setenv("BINANCE_API_KEY", "key")
    monkeypatch.setenv("BINANCE_API_SECRET", "secret")
    monkeypatch.setattr(account.httpx, "get", lambda url, **kwargs: calls.append(url) or Response())
    account.spot_account()
    assert calls and "/api/v3/account?" in calls[0]
    assert "/order" not in calls[0]


def test_real_order_gate_is_closed_and_preview_is_local_only():
    preview = orders.preview(symbol="BTCUSDT", side="BUY", order_type="LIMIT",
                             quantity=0.001, price=50000)
    assert preview["enabled"] is False
    assert preview["mode"] == "preview_only"
    try:
        orders.submit(market="spot", symbol="BTCUSDT", side="BUY",
                      order_type="MARKET", quantity=0.001,
                      confirmation="I_CONFIRM_THIS_ORDER")
    except orders.LiveOrdersDisabled:
        pass
    else:
        raise AssertionError("real order gate unexpectedly opened")


def test_real_order_endpoint_requires_two_gates_and_confirmation(monkeypatch):
    monkeypatch.setenv("BINANCE_LIVE_ORDERS", "1")
    monkeypatch.setenv("BINANCE_LIVE_CONFIRM", "I_UNDERSTAND_REAL_TRADING")
    try:
        orders.submit(market="spot", symbol="BTCUSDT", side="BUY", order_type="MARKET",
                      quantity=0.001, confirmation="wrong")
    except orders.LiveOrdersDisabled:
        pass
    else:
        raise AssertionError("real order confirmation gate was bypassed")
