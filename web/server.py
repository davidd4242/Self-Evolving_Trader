"""实战看盘服务。启动：python -m web.server  然后打开 http://127.0.0.1:8777/

只绑定 127.0.0.1。/replay/ 下是原来的回放器（viz 目录）。
"""
from __future__ import annotations
import sys
from uuid import uuid4
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from sim import config as C
from sim.config import CYCLES
from web.card_browser import browse_cards
from web.live import LiveEngine, saved_market
from web.auth import API_TOKEN, authorized
from web import binance_account as BA
from web import binance_orders as BO

STATIC = Path(__file__).resolve().parent / "static"
BINANCE_GUIDE = STATIC / "binance-guide"
CLOUD_GUIDE = STATIC / "cloud-guide"
VIZ = ROOT / "viz"
PORT = 8777
RUN_ID = uuid4().hex

app = FastAPI(title="Self-Evolving Trader Live")

_TRUSTED_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _trusted_host(request: Request) -> bool:
    raw = (request.headers.get("host") or "").strip()
    host = raw[1:raw.find("]")] if raw.startswith("[") and "]" in raw else raw.split(":", 1)[0]
    host = host.lower()
    return host in _TRUSTED_HOSTS


@app.middleware("http")
async def require_api_auth(request: Request, call_next):
    """Protect every dashboard API route with a local bearer token/cookie."""
    if not _trusted_host(request):
        return JSONResponse({"detail": "不接受未信任的 Host"}, status_code=421)
    if request.url.path.startswith("/api/") and not authorized(
            request.headers.get("authorization"), request.cookies.get("trader_api_token")):
        return JSONResponse({"detail": "需要 API token"}, status_code=401,
                            headers={"WWW-Authenticate": "Bearer"})
    response = await call_next(request)
    if request.url.path == "/":
        response.set_cookie("trader_api_token", API_TOKEN, httponly=True,
                            samesite="strict", secure=False, path="/")
    return response
manager = None
if C.MULTI_MARKET_ENABLED:
    from web.markets import MarketManager
    manager = MarketManager()
else:
    symbol, interval, source = saved_market()
    engine = LiveEngine(symbol, interval, source=source)


@app.on_event("startup")
def _start():
    import threading
    threading.Thread(target=(manager or engine).start, daemon=True).start()


@app.on_event('shutdown')
def _stop():
    (manager or engine).stop()


if manager is not None:
    @app.get('/api/markets')
    def api_markets():
        return manager.list_markets()

    @app.post('/api/markets')
    async def api_add_markets(req: Request):
        return await run_in_threadpool(manager.add, await req.json())

    @app.post('/api/markets/{market_id}/select')
    def api_select_market(market_id: str):
        return manager.select(market_id)

    @app.delete('/api/markets/{market_id}')
    def api_remove_market(market_id: str):
        return manager.remove(market_id)


def _read(method, *args):
    if manager is not None:
        data = manager.read(method, *args)
    else:
        data = getattr(engine, method)(*args)
        if method in ('state', 'get_config'):
            data = dict(data, multi_market=False)
    if method == 'state':
        data['run_id'] = RUN_ID
    return JSONResponse(data)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/state")
def api_state():
    return _read('state')


@app.get("/api/bars")
def api_bars():
    return _read('bars')


@app.get("/api/heat")
def api_heat(since: int = 0):
    return _read('heat_payload', since)


@app.get("/api/trace")
def api_trace():
    return _read('trace')


@app.get("/api/account/status")
def api_account_status():
    return {"configured": BA.configured(), "mode": "read_only", "live_orders_enabled": False}


@app.post("/api/account/credentials")
async def api_account_credentials(req: Request):
    body = await req.json()
    BA.store_credentials(str(body.get("api_key", "")), str(body.get("api_secret", "")))
    return {"ok": True, "configured": BA.configured(), "mode": "read_only"}


@app.get("/api/account/spot")
def api_account_spot():
    return BA.spot_account()


@app.get("/api/account/futures")
def api_account_futures():
    return BA.futures_account()


@app.get("/api/trading/status")
def api_trading_status():
    return BO.status()


@app.post("/api/trading/preview")
async def api_trading_preview(req: Request):
    return BO.preview(**(await req.json()))


@app.post("/api/trading/order")
async def api_trading_order(req: Request):
    return BO.submit(**(await req.json()))


@app.post("/api/toggle")
def api_toggle(req: Request):
    if manager is not None:
        return JSONResponse(manager.toggle(req.headers.get('x-market-id')))
    return JSONResponse({"paused": engine.toggle_pause()})


@app.post("/api/switch")
async def api_switch(req: Request):
    body = await req.json()
    if manager is not None:
        return await run_in_threadpool(manager.set_config, body, req.headers.get('x-market-id'), switch_only=True)
    return JSONResponse(engine.request_switch(body.get("symbol"), body.get("interval"), body.get("source")))


@app.get("/api/config")
def api_config():
    return _read('get_config')


@app.post("/api/config")
async def api_set_config(req: Request):
    body = await req.json()
    if manager is not None:
        return await run_in_threadpool(manager.set_config, body, req.headers.get('x-market-id'))
    result = engine.set_config(body)
    if result.get('config') is not None:
        result['config']['multi_market'] = False
    return JSONResponse(result)


@app.get("/api/experience-cards")
def api_experience_cards(source: str = "backtest", cycle: str = CYCLES[0], page: int = Query(1, ge=1)):
    if source not in ("backtest", "live") or cycle not in CYCLES:
        return JSONResponse({"error": "无效的经验卡来源或市场周期"}, status_code=400)
    return JSONResponse(browse_cards(source, cycle, page), headers={"Cache-Control": "no-store"})


@app.post("/api/feishu/test")
def api_feishu_test(req: Request):
    if req.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        return JSONResponse({"ok": False, "error": "请从飞书通知设置中发起测试"}, status_code=415)
    target = manager.selected()[1] if manager is not None else engine
    return JSONResponse(target.test_feishu())


@app.get("/api/stream")
def api_stream():
    """AI 实时分析：SSE 流式推送（思考 + 正文增量）。"""
    return StreamingResponse((manager or engine).stream_events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")
if BINANCE_GUIDE.exists():
    app.mount("/binance-guide", StaticFiles(directory=BINANCE_GUIDE, html=True), name="binance-guide")
if CLOUD_GUIDE.exists():
    app.mount("/cloud-guide", StaticFiles(directory=CLOUD_GUIDE, html=True), name="cloud-guide")
if VIZ.exists():
    app.mount("/replay", StaticFiles(directory=VIZ, html=True), name="replay")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
