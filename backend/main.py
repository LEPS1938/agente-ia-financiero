import asyncio
import time
from fastapi import FastAPI, Depends, HTTPException, Header, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from backend.config import settings
from backend.database import init_db, get_connection, log_error, verify_audit_chain
from backend.market_api import fetch_closed_candles
from backend.predictor import compute_features_and_predict, add_technical_indicators, run_walk_forward_backtest
from backend.llm_agent import consult_local_ollama
from backend.risk_engine import evaluate_risk
from backend.paper_engine import execute_paper_cycle, get_performance_metrics

init_db()
app = FastAPI(title="Agente IA Cuantitativo - Modo Paper")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "[http://127.0.0.1:5173](http://127.0.0.1:5173)"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def verify_api_key(x_api_key: str = Header(None)):
    if not settings.AGENT_API_KEY or x_api_key != settings.AGENT_API_KEY:
        log_error("AUTH_FAILED", "Intento de acceso con API Key ausente o inválida.")
        raise HTTPException(status_code=401, detail="Acceso denegado: API Key inválida o ausente.")
    return x_api_key

def _build_full_state() -> dict:
    conn = get_connection()
    port = dict(conn.execute("SELECT * FROM portfolio_state WHERE id = 1").fetchone())
    logs = [dict(r) for r in conn.execute("SELECT * FROM decisions_log ORDER BY id DESC LIMIT 30").fetchall()]
    trades = [dict(r) for r in conn.execute("SELECT * FROM trades_history ORDER BY id DESC LIMIT 20").fetchall()]
    errors = [dict(r) for r in conn.execute("SELECT * FROM error_logs ORDER BY id DESC LIMIT 10").fetchall()]
    wins = conn.execute("SELECT COUNT(*) as c FROM trades_history WHERE net_pnl > 0").fetchone()["c"]
    total = conn.execute("SELECT COUNT(*) as c FROM trades_history").fetchone()["c"]
    conn.close()

    return {
        "symbol": settings.SYMBOL,
        "timeframe": settings.TIMEFRAME,
        "paper_mode": settings.PAPER_MODE,
        "strategy_mode": "LONG_ONLY_SPOT",
        "portfolio": port,
        "decisions": logs,
        "trades": trades,
        "errors": errors,
        "metrics": get_performance_metrics(),
        "audit_chain": verify_audit_chain(),
        "trades_stats": {"wins": wins, "total": total}
    }

@app.get("/api/state")
def get_dashboard_state():
    return _build_full_state()

@app.get("/api/candles")
def get_market_candles():
    try:
        df = fetch_closed_candles(limit=60)
        df_ind = add_technical_indicators(df).tail(35).fillna(0.0)
        candles = []
        for _, r in df_ind.iterrows():
            candles.append({
                "date": r["open_time"].strftime("%m-%d"),
                "open": round(float(r["open"]), 2),
                "high": round(float(r["high"]), 2),
                "low": round(float(r["low"]), 2),
                "close": round(float(r["close"]), 2),
                "sma20": round(float(r["sma_20"]), 2),
                "vwap20": round(float(r["vwap_20"]), 2),
                "rsi14": round(float(r["rsi_14"]), 2),
                "atr14": round(float(r["atr_14"]), 2)
            })
        return {"candles": candles, "backtest": run_walk_forward_backtest(df)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/audit/export")
def export_audit_log():
    conn = get_connection()
    rows = [dict(r) for r in conn.execute("SELECT * FROM decisions_log ORDER BY id ASC").fetchall()]
    conn.close()
    return {"chain_verification": verify_audit_chain(), "records": rows}

@app.post("/api/control/{action}", dependencies=[Depends(verify_api_key)])
def control_agent(action: str):
    if action not in ["RUNNING", "PAUSED", "STOPPED"]:
        raise HTTPException(status_code=400, detail="Estado no válido.")
    conn = get_connection()
    conn.execute("UPDATE portfolio_state SET status = ? WHERE id = 1", (action,))
    conn.commit()
    conn.close()
    return {"status": action, "message": f"Agente cambiado a estado {action}."}

@app.post("/api/kill-switch", dependencies=[Depends(verify_api_key)])
def toggle_kill_switch():
    conn = get_connection()
    cur = conn.cursor()
    current = cur.execute("SELECT kill_switch FROM portfolio_state WHERE id = 1").fetchone()["kill_switch"]
    new_val = 0 if current == 1 else 1
    new_status = "STOPPED" if new_val == 1 else "PAUSED"
    cur.execute("UPDATE portfolio_state SET kill_switch = ?, status = ? WHERE id = 1", (new_val, new_status))
    conn.commit()
    conn.close()
    state_txt = "ACTIVADO (Operaciones bloqueadas)" if new_val == 1 else "REARMADO (Listo para operar)"
    return {"kill_switch": new_val, "message": f"Kill Switch {state_txt}"}

@app.post("/api/cycle/run", dependencies=[Depends(verify_api_key)])
def run_single_cycle():
    t0 = time.time()
    state = _build_full_state()
    port = state["portfolio"]

    if port["kill_switch"] == 1:
        raise HTTPException(status_code=423, detail="KILL SWITCH ACTIVO: Rearma el sistema antes de ejecutar ciclos.")
    if port["status"] == "STOPPED":
        raise HTTPException(status_code=409, detail="El agente está DETENIDO. Inícialo antes de ejecutar ciclos.")

    try:
        df_candles = fetch_closed_candles(limit=65)
        features = compute_features_and_predict(df_candles)
        proposal = consult_local_ollama(features, port)
        risk_eval = evaluate_risk(
            proposal.accion,
            features["close_price"],
            port,
            atr_14=features["atr_14"],
            trades_stats=state["trades_stats"]
        )
        result = execute_paper_cycle(features, proposal, risk_eval)
        latency = round(time.time() - t0, 3)
        return {
            "cycle": result,
            "features": features,
            "proposal": proposal.model_dump(),
            "risk_eval": risk_eval,
            "latency_sec": latency
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.websocket("/ws/stream")
async def websocket_stream(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            await websocket.send_json(_build_full_state())
            await asyncio.sleep(5)
    except WebSocketDisconnect:
        pass