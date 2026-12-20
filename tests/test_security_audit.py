from pathlib import Path

from web.auth import authorized
from web.server import _trusted_host
from sim.model_security import validate_base
from sim import llm


ROOT = Path(__file__).resolve().parents[1]


def test_api_token_requires_matching_bearer_or_cookie():
    assert not authorized("Bearer wrong", None)
    assert not authorized(None, "wrong")
    # The implementation's token is intentionally not exposed by the API.
    from web.auth import API_TOKEN
    assert authorized(f"Bearer {API_TOKEN}", None)
    assert authorized(None, API_TOKEN)


def test_dashboard_rejects_untrusted_host_header():
    class Request:
        def __init__(self, host):
            self.headers = {"host": host}
    assert _trusted_host(Request("127.0.0.1:8777"))
    assert _trusted_host(Request("[::1]:8777"))
    assert not _trusted_host(Request("attacker.example"))


def test_model_allowlist_rejects_plain_http_private_and_unknown_hosts():
    for url in ("http://api.deepseek.com", "https://localhost/v1",
                "https://127.0.0.1/v1", "https://attacker.example/v1",
                "https://api.deepseek.com:8443/v1"):
        try:
            validate_base(url)
        except ValueError:
            pass
        else:
            raise AssertionError(f"unapproved model URL accepted: {url}")
    assert validate_base("https://api.deepseek.com/v1") == "https://api.deepseek.com/v1"


def test_repository_has_no_real_order_api_or_mt5_trade_call():
    forbidden = ("mt5.order_send", "order_send(", "/fapi/v1/order",
                 "/api/v3/order", "create_order(", "cancel_order(",
                 "close_position(")
    for folder in (ROOT / "sim", ROOT / "web", ROOT / "microstructure"):
        for path in folder.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if path.name == "binance_orders.py":
                continue
            for marker in forbidden:
                assert marker not in text, f"real trading marker {marker} found in {path}"


def test_codex_cli_backend_uses_selected_model_and_reasoning(monkeypatch):
    monkeypatch.setattr(llm, "OVERRIDE_BASE", "codex-cli://local")
    monkeypatch.setattr(llm, "OVERRIDE_MODEL", "gpt-6.2-sol")
    monkeypatch.setattr(llm, "OVERRIDE_REASONING_EFFORT", "medium")
    cfg = llm.model_config()
    assert cfg["backend"] == "codex-cli"
    assert cfg["model"] == "gpt-6.2-sol"
    assert cfg["reasoning_effort"] == "medium"
