import os
from dotenv import load_dotenv

load_dotenv()

class Settings:
    PAPER_MODE: bool = os.getenv("PAPER_MODE", "true").lower() == "true"
    AGENT_API_KEY: str = os.getenv("AGENT_API_KEY", "")
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "https://192.168.4.59:8443")
    OLLAMA_API_KEY: str = os.getenv("OLLAMA_API_KEY", "")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:14b")
    SSL_CERT_PATH: str = os.getenv("SSL_CERT_PATH", "localia-root-ca.crt")

    MARKET_API_URL: str = os.getenv("MARKET_API_URL", "https://api.mexc.com/api/v3/klines")
    SYMBOL: str = os.getenv("SYMBOL", "BTCUSDT")
    TIMEFRAME: str = os.getenv("TIMEFRAME", "1d")

    INITIAL_CAPITAL: float = float(os.getenv("INITIAL_CAPITAL", "50000.0"))
    TRADING_FEE: float = float(os.getenv("TRADING_FEE", "0.001"))
    SPREAD_PCT: float = float(os.getenv("SPREAD_PCT", "0.0005"))
    SLIPPAGE_PCT: float = float(os.getenv("SLIPPAGE_PCT", "0.0005"))

    MAX_EXPOSURE_PCT: float = float(os.getenv("MAX_EXPOSURE_PCT", "0.50"))
    MAX_DAILY_LOSS_PCT: float = float(os.getenv("MAX_DAILY_LOSS_PCT", "0.05"))
    MAX_DRAWDOWN_PCT: float = float(os.getenv("MAX_DRAWDOWN_PCT", "0.10"))
    MAX_LOSS_STREAK: int = int(os.getenv("MAX_LOSS_STREAK", "3"))
    MAX_HOLD_CANDLES: int = int(os.getenv("MAX_HOLD_CANDLES", "5"))

    ATR_SL_MULT: float = float(os.getenv("ATR_SL_MULT", "1.5"))
    ATR_TP_MULT: float = float(os.getenv("ATR_TP_MULT", "2.2"))
    KELLY_FRACTION: float = float(os.getenv("KELLY_FRACTION", "0.25"))
    MAX_DATA_AGE_SECONDS: int = int(os.getenv("MAX_DATA_AGE_SECONDS", "90000"))

    def validate_safety(self):
        if not self.PAPER_MODE:
            raise RuntimeError("SEGURIDAD CR?TICA: Modo real deshabilitado. Solo PAPER_MODE=true permitido.")
        forbidden = ["api.binance.com/api/v3/order", "api.alpaca.markets", "live", "real_order"]
        if any(k in self.MARKET_API_URL.lower() for k in forbidden):
            raise RuntimeError("SEGURIDAD CR?TICA: Endpoint de ejecuci?n real rechazado.")

settings = Settings()
settings.validate_safety()
