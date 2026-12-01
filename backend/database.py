import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from backend.config import settings

DB_PATH = "agente_trading.db"

def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def _ensure_columns(cur, table: str, cols: dict[str, str]):
    existing = {row["name"] for row in cur.execute(f"PRAGMA table_info({table})").fetchall()}
    for col, definition in cols.items():
        if col not in existing:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {definition}")

def init_db():
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS portfolio_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            cash REAL NOT NULL,
            position_qty REAL NOT NULL,
            avg_entry_price REAL NOT NULL,
            equity REAL NOT NULL,
            status TEXT NOT NULL
        )
    """)
    _ensure_columns(cur, "portfolio_state", {
        "stop_loss": "REAL DEFAULT 0.0",
        "take_profit": "REAL DEFAULT 0.0",
        "candles_held": "INTEGER DEFAULT 0",
        "peak_equity": f"REAL DEFAULT {settings.INITIAL_CAPITAL}",
        "loss_streak": "INTEGER DEFAULT 0",
        "kill_switch": "INTEGER DEFAULT 0"
    })

    cur.execute("SELECT COUNT(*) as c FROM portfolio_state")
    if cur.fetchone()["c"] == 0:
        cur.execute("""
            INSERT INTO portfolio_state (
                id, cash, position_qty, avg_entry_price, equity, status,
                stop_loss, take_profit, candles_held, peak_equity, loss_streak, kill_switch
            ) VALUES (1, ?, 0.0, 0.0, ?, 'PAUSED', 0.0, 0.0, 0, ?, 0, 0)
        """, (settings.INITIAL_CAPITAL, settings.INITIAL_CAPITAL, settings.INITIAL_CAPITAL))

    cur.execute("""
        CREATE TABLE IF NOT EXISTS processed_candles (
            candle_timestamp TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            close_price REAL NOT NULL,
            processed_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS decisions_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            candle_date TEXT NOT NULL,
            symbol TEXT NOT NULL,
            forecast REAL NOT NULL,
            proposed_action TEXT NOT NULL,
            final_action TEXT NOT NULL,
            justification TEXT NOT NULL,
            risk_status TEXT NOT NULL,
            executed_qty REAL NOT NULL,
            price REAL NOT NULL,
            fee REAL NOT NULL,
            equity_after REAL NOT NULL
        )
    """)
    _ensure_columns(cur, "decisions_log", {
        "stop_loss": "REAL DEFAULT 0.0",
        "take_profit": "REAL DEFAULT 0.0",
        "kelly_fraction": "REAL DEFAULT 0.0",
        "confidence": "REAL DEFAULT 0.0",
        "agent_votes": "TEXT DEFAULT '{}'",
        "prev_hash": "TEXT DEFAULT 'GENESIS'",
        "record_hash": "TEXT DEFAULT ''"
    })

    cur.execute("""
        CREATE TABLE IF NOT EXISTS trades_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_date TEXT NOT NULL,
            exit_date TEXT NOT NULL,
            side TEXT NOT NULL,
            qty REAL NOT NULL,
            entry_price REAL NOT NULL,
            exit_price REAL NOT NULL,
            total_costs REAL NOT NULL,
            net_pnl REAL NOT NULL,
            net_return_pct REAL NOT NULL,
            exit_reason TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS error_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            error_type TEXT NOT NULL,
            detail TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()

def compute_chain_hash(prev_hash: str, payload: dict) -> str:
    canonical = json.dumps({"prev_hash": prev_hash, **payload}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

def verify_audit_chain() -> dict:
    conn = get_connection()
    rows = [dict(r) for r in conn.execute("SELECT * FROM decisions_log ORDER BY id ASC").fetchall()]
    conn.close()
    prev = "GENESIS"
    valid_count = 0
    for r in rows:
        if not r.get("record_hash"):
            continue
        payload = {
            "timestamp": r["timestamp"],
            "candle_date": r["candle_date"],
            "symbol": r["symbol"],
            "forecast": round(float(r["forecast"]), 8),
            "proposed_action": r["proposed_action"],
            "final_action": r["final_action"],
            "risk_status": r["risk_status"],
            "executed_qty": round(float(r["executed_qty"]), 8),
            "price": round(float(r["price"]), 4),
            "equity_after": round(float(r["equity_after"]), 4),
        }
        expected = compute_chain_hash(prev, payload)
        if r["record_hash"] != expected:
            return {"valid": False, "broken_at_id": r["id"], "verified_records": valid_count}
        prev = r["record_hash"]
        valid_count += 1
    return {"valid": True, "verified_records": valid_count, "latest_hash": prev}

def log_error(error_type: str, detail: str):
    conn = get_connection()
    conn.execute(
        "INSERT INTO error_logs (timestamp, error_type, detail) VALUES (?, ?, ?)",
        (datetime.now(timezone.utc).isoformat(), error_type, detail)
    )
    conn.commit()
    conn.close()