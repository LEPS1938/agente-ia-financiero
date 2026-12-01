import json
import math
from datetime import datetime, timezone
from backend.config import settings
from backend.database import get_connection, compute_chain_hash
from backend.risk_engine import wilson_lower_bound

def get_performance_metrics() -> dict:
    conn = get_connection()
    trades = [dict(r) for r in conn.execute("SELECT * FROM trades_history ORDER BY id ASC").fetchall()]
    port = dict(conn.execute("SELECT * FROM portfolio_state WHERE id = 1").fetchone())
    conn.close()

    total = len(trades)
    wins = sum(1 for t in trades if t["net_pnl"] > 0)
    win_rate = round((wins / total) * 100.0, 2) if total > 0 else 0.0
    w_low, w_high = wilson_lower_bound(wins, total)

    gross_profit = sum(t["net_pnl"] for t in trades if t["net_pnl"] > 0)
    gross_loss = abs(sum(t["net_pnl"] for t in trades if t["net_pnl"] < 0))
    profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (99.0 if gross_profit > 0 else 0.0)
    expectancy = round(sum(t["net_pnl"] for t in trades) / total, 2) if total > 0 else 0.0

    rets = [t["net_return_pct"] / 100.0 for t in trades]
    if len(rets) > 1:
        mean_r = sum(rets) / len(rets)
        std_r = math.sqrt(sum((r - mean_r)**2 for r in rets) / (len(rets) - 1))
        sharpe = round((mean_r / std_r) * math.sqrt(365), 2) if std_r > 0 else 0.0
    else:
        sharpe = 0.0

    peak = max(port.get("peak_equity", settings.INITIAL_CAPITAL), port["equity"])
    max_dd = round(((peak - port["equity"]) / peak) * 100.0, 2) if peak > 0 else 0.0

    target_rr = settings.ATR_TP_MULT / settings.ATR_SL_MULT
    breakeven_wr = round((1.0 / (1.0 + target_rr)) * 100.0, 2)

    return {
        "total_trades": total,
        "wins": wins,
        "win_rate_pct": win_rate,
        "wilson_ci_95": [round(w_low * 100, 1), round(w_high * 100, 1)],
        "profit_factor": profit_factor,
        "expectancy_usd": expectancy,
        "sharpe_ratio": sharpe,
        "max_drawdown_pct": max_dd,
        "breakeven_win_rate_pct": breakeven_wr,
        "cost_per_side_pct": round((settings.TRADING_FEE + settings.SPREAD_PCT + settings.SLIPPAGE_PCT) * 100, 3)
    }

def execute_paper_cycle(features: dict, proposal, risk_eval: dict) -> dict:
    conn = get_connection()
    cur = conn.cursor()

    candle_ts = features["candle_date"]
    market_price = features["close_price"]
    final_action = risk_eval["final_action"]
    risk_status = risk_eval["risk_status"]

    cur.execute("SELECT candle_timestamp FROM processed_candles WHERE candle_timestamp = ?", (candle_ts,))
    if cur.fetchone():
        conn.close()
        return {
            "status": "SKIPPED_DUPLICATE",
            "final_action": "MANTENER",
            "detail": f"Vela {candle_ts} ya fue procesada previamente."
        }

    cur.execute("SELECT * FROM portfolio_state WHERE id = 1")
    port = dict(cur.fetchone())

    cash = port["cash"]
    qty = port["position_qty"]
    avg_entry = port["avg_entry_price"]
    sl_active = port.get("stop_loss", 0.0)
    tp_active = port.get("take_profit", 0.0)
    candles_held = port.get("candles_held", 0)
    peak_equity = port.get("peak_equity", settings.INITIAL_CAPITAL)
    loss_streak = port.get("loss_streak", 0)

    executed_qty = 0.0
    total_cost_usd = 0.0
    exec_price = market_price
    friction_pct = settings.SPREAD_PCT + settings.SLIPPAGE_PCT

    if final_action == "COMPRAR":
        exec_price = round(market_price * (1.0 + friction_pct), 4)
        budget = cash * risk_eval["position_pct"]
        executed_qty = round(budget / (exec_price * (1.0 + settings.TRADING_FEE)), 6)
        gross_cost = executed_qty * exec_price
        fee = gross_cost * settings.TRADING_FEE
        total_cost_usd = round(fee + (executed_qty * market_price * friction_pct), 4)
        cash -= (gross_cost + fee)
        qty = executed_qty
        avg_entry = exec_price
        sl_active = risk_eval["stop_loss"]
        tp_active = risk_eval["take_profit"]
        candles_held = 0

    elif final_action == "VENDER" and qty > 0:
        exec_price = round(market_price * (1.0 - friction_pct), 4)
        executed_qty = qty
        gross_proceeds = executed_qty * exec_price
        fee = gross_proceeds * settings.TRADING_FEE
        total_cost_usd = round(fee + (executed_qty * market_price * friction_pct), 4)
        net_proceeds = gross_proceeds - fee

        entry_cost = executed_qty * avg_entry
        net_pnl = round(net_proceeds - entry_cost, 2)
        net_ret_pct = round((net_pnl / entry_cost) * 100.0, 3) if entry_cost > 0 else 0.0
        loss_streak = 0 if net_pnl > 0 else (loss_streak + 1)

        cur.execute("""
            INSERT INTO trades_history (
                entry_date, exit_date, side, qty, entry_price, exit_price,
                total_costs, net_pnl, net_return_pct, exit_reason
            ) VALUES (?, ?, 'LONG', ?, ?, ?, ?, ?, ?, ?)
        """, (
            candle_ts, candle_ts, executed_qty, avg_entry, exec_price,
            total_cost_usd, net_pnl, net_ret_pct, risk_eval.get("exit_reason") or "SIGNAL_EXIT"
        ))

        cash += net_proceeds
        qty = 0.0
        avg_entry = 0.0
        sl_active = 0.0
        tp_active = 0.0
        candles_held = 0

    elif qty > 0:
        candles_held += 1

    equity = round(cash + (qty * market_price), 2)
    peak_equity = max(peak_equity, equity)

    cur.execute("""
        UPDATE portfolio_state
        SET cash = ?, position_qty = ?, avg_entry_price = ?, equity = ?,
            stop_loss = ?, take_profit = ?, candles_held = ?, peak_equity = ?, loss_streak = ?
        WHERE id = 1
    """, (cash, qty, avg_entry, equity, sl_active, tp_active, candles_held, peak_equity, loss_streak))

    cur.execute(
        "INSERT INTO processed_candles (candle_timestamp, symbol, close_price, processed_at) VALUES (?, ?, ?, ?)",
        (candle_ts, settings.SYMBOL, market_price, datetime.now(timezone.utc).isoformat())
    )

    last_row = cur.execute("SELECT record_hash FROM decisions_log ORDER BY id DESC LIMIT 1").fetchone()
    prev_hash = last_row["record_hash"] if (last_row and last_row["record_hash"]) else "GENESIS"
    now_iso = datetime.now(timezone.utc).isoformat()

    hash_payload = {
        "timestamp": now_iso,
        "candle_date": candle_ts,
        "symbol": settings.SYMBOL,
        "forecast": round(float(features["forecast_return"]), 8),
        "proposed_action": proposal.accion,
        "final_action": final_action,
        "risk_status": risk_status,
        "executed_qty": round(float(executed_qty), 8),
        "price": round(float(exec_price), 4),
        "equity_after": round(float(equity), 4),
    }
    record_hash = compute_chain_hash(prev_hash, hash_payload)
    votes_json = json.dumps([v.model_dump() for v in proposal.votos_agentes], ensure_ascii=False)

    cur.execute("""
        INSERT INTO decisions_log (
            timestamp, candle_date, symbol, forecast, proposed_action, final_action,
            justification, risk_status, executed_qty, price, fee, equity_after,
            stop_loss, take_profit, kelly_fraction, confidence, agent_votes, prev_hash, record_hash
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        now_iso, candle_ts, settings.SYMBOL, features["forecast_return"],
        proposal.accion, final_action, proposal.justificacion, risk_status,
        executed_qty, exec_price, total_cost_usd, equity,
        sl_active, tp_active, risk_eval["position_pct"], proposal.confianza,
        votes_json, prev_hash, record_hash
    ))

    conn.commit()
    conn.close()

    return {
        "status": "EXECUTED",
        "candle_date": candle_ts,
        "final_action": final_action,
        "risk_status": risk_status,
        "equity": equity,
        "record_hash": record_hash
    }
