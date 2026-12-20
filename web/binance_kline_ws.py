"""Public Binance kline WebSocket with REST fallback handled by LiveEngine."""
from __future__ import annotations

import json
import re
import threading
import time


class KlineStream:
    def __init__(self, symbol: str, interval: str, *, spot: bool, on_bar):
        self.symbol = symbol.upper()
        self.interval = interval
        self.spot = spot
        self.on_bar = on_bar
        self._stop = threading.Event()
        self._thread = None
        self._socket = None
        if not re.fullmatch(r"[A-Z0-9_]+", self.symbol):
            raise ValueError("invalid Binance symbol")

    @property
    def url(self):
        host = "stream.binance.com:9443" if self.spot else "fstream.binance.com"
        return f"wss://{host}/ws/{self.symbol.lower()}@kline_{self.interval}"

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        import websocket
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(websocket.create_connection,),
                                        daemon=True, name=f"{self.symbol}-kline")
        self._thread.start()

    def stop(self):
        self._stop.set()
        ws = self._socket
        if ws is not None:
            try:
                ws.close(timeout=1)
            except OSError:
                pass
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=.5)
        self._thread = None

    def _run(self, connect):
        delay = 1
        while not self._stop.is_set():
            ws = None
            try:
                ws = connect(self.url, timeout=8)
                self._socket = ws
                ws.settimeout(60)
                delay = 1
                while not self._stop.is_set():
                    msg = json.loads(ws.recv())
                    k = msg.get("k") or {}
                    if msg.get("e") != "kline" or msg.get("s") != self.symbol:
                        continue
                    self.on_bar({
                        "time": int(k["t"]) // 1000,
                        "open": float(k["o"]), "high": float(k["h"]),
                        "low": float(k["l"]), "close": float(k["c"]),
                        "tick_volume": float(k.get("v", 0)),
                        "quote_volume": float(k.get("q", 0)),
                        "trade_count": int(k.get("n", 0)),
                        "taker_buy_volume": float(k.get("V", 0)),
                        "taker_buy_quote_volume": float(k.get("Q", 0)),
                        "closed": bool(k.get("x")),
                    })
            except Exception:
                if not self._stop.is_set():
                    time.sleep(delay)
                    delay = min(30, delay * 2)
            finally:
                self._socket = None
                if ws is not None:
                    try:
                        ws.close(timeout=1)
                    except OSError:
                        pass
