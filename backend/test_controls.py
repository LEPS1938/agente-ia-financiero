from fastapi.testclient import TestClient
from backend.main import app
from backend.config import settings
from backend.risk_engine import evaluate_risk

client = TestClient(app)

def test_1_invalid_api_key():
    res = client.post("/api/control/RUNNING", headers={"X-API-Key": "clave_falsa"})
    assert res.status_code == 401

def test_2_valid_api_key_control():
    res = client.post("/api/control/PAUSED", headers={"X-API-Key": settings.AGENT_API_KEY})
    assert res.status_code == 200

def test_3_risk_insufficient_balance():
    res = evaluate_risk("COMPRAR", 50000.0, {"cash": 0.0, "position_qty": 0.0}, atr_14=1000.0)
    assert res["final_action"] == "MANTENER"
    assert "Saldo insuficiente" in res["risk_status"]

def test_4_risk_no_short_selling():
    res = evaluate_risk("VENDER", 50000.0, {"cash": 50000.0, "position_qty": 0.0}, atr_14=1000.0)
    assert res["final_action"] == "MANTENER"
    assert "ventas en corto prohibidas" in res["risk_status"]

def test_5_risk_max_daily_loss():
    res = evaluate_risk("COMPRAR", 50000.0, {"cash": 40000.0, "position_qty": 0.0}, atr_14=1000.0)
    assert res["final_action"] == "MANTENER"
    assert "BLOQUEADO POR RIESGO" in res["risk_status"]

def test_6_kill_switch_veto():
    res = evaluate_risk("COMPRAR", 50000.0, {"cash": 50000.0, "position_qty": 0.0, "kill_switch": 1}, atr_14=1000.0)
    assert res["final_action"] == "MANTENER"
    assert "KILL SWITCH" in res["risk_status"]