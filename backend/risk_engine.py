import math
from backend.config import settings

def wilson_lower_bound(wins: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if total == 0:
        return 0.50, 0.50
    phat = wins / total
    denom = 1 + z**2 / total
    center = phat + z**2 / (2 * total)
    rad = z * math.sqrt((phat * (1 - phat) + z**2 / (4 * total)) / total)
    low = max(0.0, (center - rad) / denom)
    high = min(1.0, (center + rad) / denom)
    return round(low, 4), round(high, 4)

def compute_kelly_fraction(win_rate_low: float, rr_net: float, total_trades: int) -> float:
    if total_trades < 5 or rr_net <= 0:
        return min(0.20, settings.MAX_EXPOSURE_PCT)
    full_kelly = win_rate_low - ((1.0 - win_rate_low) / rr_net)
    fractional = max(0.05, full_kelly * settings.KELLY_FRACTION)
    return round(min(fractional, 0.50, settings.MAX_EXPOSURE_PCT), 4)

def evaluate_risk(proposal_action: str, price: float, portfolio: dict, atr_14: float = 0.0, trades_stats: dict | None = None) -> dict:
    cash = portfolio["cash"]
    qty = portfolio["position_qty"]
    sl_active = portfolio.get("stop_loss", 0.0)
    tp_active = portfolio.get("take_profit", 0.0)
    candles_held = portfolio.get("candles_held", 0)
    peak_equity = max(portfolio.get("peak_equity", settings.INITIAL_CAPITAL), settings.INITIAL_CAPITAL)
    loss_streak = portfolio.get("loss_streak", 0)
    kill_switch = portfolio.get("kill_switch", 0)

    equity = cash + (qty * price)
    atr = atr_14 if atr_14 > 0 else price * 0.02

    if kill_switch == 1:
        return {
            "final_action": "MANTENER",
            "risk_status": "VETO KILL SWITCH: Sistema bloqueado manualmente hasta rearme.",
            "stop_loss": sl_active, "take_profit": tp_active, "position_pct": 0.0, "rr_net": 0.0, "exit_reason": ""
        }

    if qty > 0:
        if sl_active > 0 and price <= sl_active:
            return {
                "final_action": "VENDER",
                "risk_status": f"SALIDA AUTOMATICA [1-STOP LOSS]: Precio ({price:.2f}) <= SL ({sl_active:.2f}).",
                "stop_loss": 0.0, "take_profit": 0.0, "position_pct": 0.0, "rr_net": 0.0, "exit_reason": "STOP_LOSS"
            }
        if tp_active > 0 and price >= tp_active:
            return {
                "final_action": "VENDER",
                "risk_status": f"SALIDA AUTOMATICA [2-TAKE PROFIT]: Precio ({price:.2f}) >= TP ({tp_active:.2f}).",
                "stop_loss": 0.0, "take_profit": 0.0, "position_pct": 0.0, "rr_net": 0.0, "exit_reason": "TAKE_PROFIT"
            }
        if candles_held >= settings.MAX_HOLD_CANDLES:
            return {
                "final_action": "VENDER",
                "risk_status": f"SALIDA AUTOMATICA [3-TIEMPO MAXIMO]: {candles_held} velas alcanzadas.",
                "stop_loss": 0.0, "take_profit": 0.0, "position_pct": 0.0, "rr_net": 0.0, "exit_reason": "MAX_TIME"
            }
        if proposal_action == "VENDER":
            return {
                "final_action": "VENDER",
                "risk_status": "APROBADO [4-SENAL CONTRARIA]: Cierre de posicion larga permitido.",
                "stop_loss": 0.0, "take_profit": 0.0, "position_pct": 0.0, "rr_net": 0.0, "exit_reason": "SIGNAL_EXIT"
            }
        return {
            "final_action": "MANTENER",
            "risk_status": f"EN POSICION (Vela {candles_held+1}/{settings.MAX_HOLD_CANDLES}): SL={sl_active:.2f} | TP={tp_active:.2f}.",
            "stop_loss": sl_active, "take_profit": tp_active, "position_pct": 0.0, "rr_net": 0.0, "exit_reason": ""
        }

    min_allowed_equity = settings.INITIAL_CAPITAL * (1.0 - settings.MAX_DAILY_LOSS_PCT)
    if equity < min_allowed_equity:
        return {
            "final_action": "MANTENER",
            "risk_status": f"BLOQUEADO POR RIESGO: Patrimonio ({equity:.2f}) bajo limite de perdida maxima ({min_allowed_equity:.2f}).",
            "stop_loss": 0.0, "take_profit": 0.0, "position_pct": 0.0, "rr_net": 0.0, "exit_reason": ""
        }

    drawdown = (peak_equity - equity) / peak_equity
    if drawdown >= settings.MAX_DRAWDOWN_PCT:
        return {
            "final_action": "MANTENER",
            "risk_status": f"BLOQUEADO POR DRAWDOWN: DD actual ({drawdown*100:.2f}%) >= limite ({settings.MAX_DRAWDOWN_PCT*100:.1f}%).",
            "stop_loss": 0.0, "take_profit": 0.0, "position_pct": 0.0, "rr_net": 0.0, "exit_reason": ""
        }

    if loss_streak >= settings.MAX_LOSS_STREAK:
        return {
            "final_action": "MANTENER",
            "risk_status": f"FRENO POR RACHA: {loss_streak} perdidas consecutivas.",
            "stop_loss": 0.0, "take_profit": 0.0, "position_pct": 0.0, "rr_net": 0.0, "exit_reason": ""
        }

    if proposal_action == "VENDER":
        return {
            "final_action": "MANTENER",
            "risk_status": "RECHAZADO: Sin posicion para vender (ventas en corto prohibidas; estrategia Long-Only spot).",
            "stop_loss": 0.0, "take_profit": 0.0, "position_pct": 0.0, "rr_net": 0.0, "exit_reason": ""
        }

    if proposal_action == "COMPRAR":
        if cash <= 10.0:
            return {
                "final_action": "MANTENER",
                "risk_status": "RECHAZADO: Saldo insuficiente para operar.",
                "stop_loss": 0.0, "take_profit": 0.0, "position_pct": 0.0, "rr_net": 0.0, "exit_reason": ""
            }

        roundtrip_cost_pct = 2.0 * (settings.TRADING_FEE + settings.SPREAD_PCT + settings.SLIPPAGE_PCT)
        sl_price = round(price - (settings.ATR_SL_MULT * atr), 2)
        tp_price = round(price + (settings.ATR_TP_MULT * atr), 2)

        risk_per_unit = max(price - sl_price, price * 0.005)
        reward_per_unit = max(tp_price - price, 0.0)
        net_reward = reward_per_unit - (price * roundtrip_cost_pct)
        rr_net = round(net_reward / risk_per_unit, 2)

        if rr_net < 1.0:
            return {
                "final_action": "MANTENER",
                "risk_status": f"RECHAZADO POR RR NETO: Ratio Riesgo/Beneficio neto ({rr_net}) < 1.0 tras costos.",
                "stop_loss": sl_price, "take_profit": tp_price, "position_pct": 0.0, "rr_net": rr_net, "exit_reason": ""
            }

        stats = trades_stats or {"wins": 0, "total": 0}
        w_low, _ = wilson_lower_bound(stats["wins"], stats["total"])
        kelly_pct = compute_kelly_fraction(w_low, rr_net, stats["total"])

        return {
            "final_action": "COMPRAR",
            "risk_status": f"APROBADO (Kelly={kelly_pct*100:.1f}%, RR_neto={rr_net}): SL=${sl_price} | TP=${tp_price}.",
            "stop_loss": sl_price,
            "take_profit": tp_price,
            "position_pct": kelly_pct,
            "rr_net": rr_net,
            "exit_reason": ""
        }

    return {
        "final_action": "MANTENER",
        "risk_status": "APROBADO: Permanecer sin cambios.",
        "stop_loss": 0.0, "take_profit": 0.0, "position_pct": 0.0, "rr_net": 0.0, "exit_reason": ""
    }
