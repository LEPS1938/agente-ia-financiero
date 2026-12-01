import time
import requests
import pandas as pd
from datetime import datetime, timezone
from backend.config import settings
from backend.database import log_error

def fetch_closed_candles(limit: int = 50) -> pd.DataFrame:
    """
    Consulta velas cerradas desde MEXC o la API del profesor con reintentos limitados.
    Descarta la vela actualmente abierta para evitar fuga de información.
    """
    params = {
        "symbol": settings.SYMBOL,
        "interval": settings.TIMEFRAME,
        "limit": limit
    }
    
    # Reintentos limitados con espera creciente (Sección 15)
    for intento in range(3):
        try:
            resp = requests.get(settings.MARKET_API_URL, params=params, timeout=10)
            if resp.status_code == 429:
                raise RuntimeError("Rate limit alcanzado en API de mercado (HTTP 429).")
            resp.raise_for_status()
            raw_data = resp.json()
            break
        except Exception as e:
            if intento == 2:
                log_error("API_ERROR", f"Fallo tras 3 intentos: {str(e)}")
                raise RuntimeError(f"API sin respuesta o límite alcanzado: {str(e)}")
            time.sleep(2 ** intento)

    if not raw_data or len(raw_data) < 25:
        log_error("DATA_INSUFFICIENT", "Datos vacíos o insuficientes recibidos.")
        raise ValueError("Datos insuficientes para calcular ventanas e indicadores.")

    # Formato estándar MEXC Klines: [open_time, open, high, low, close, volume, close_time, ...]
    df = pd.DataFrame(raw_data, columns=[
        "open_time", "open", "high", "low", "close", "volume", "close_time", "quote_vol"
    ][:len(raw_data[0])])

    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = df[col].astype(float)

    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    df["close_time"] = pd.to_datetime(df["close_time"], unit="ms", utc=True)
    df = df.sort_values("open_time").drop_duplicates(subset=["open_time"]).reset_index(drop=True)

    # Filtrar solo velas ya cerradas (close_time < ahora)
    now_utc = datetime.now(timezone.utc)
    df_closed = df[df["close_time"] < now_utc].copy()

    if df_closed.empty:
        raise ValueError("No hay velas cerradas disponibles.")

    # Validar antigüedad máxima del dato
    last_close = df_closed.iloc[-1]["close_time"]
    age_seconds = (now_utc - last_close).total_seconds()
    if age_seconds > settings.MAX_DATA_AGE_SECONDS:
        log_error("STALE_DATA", f"Dato atrasado: antigüedad de {age_seconds:.0f}s.")
        raise ValueError(f"Dato atrasado ({age_seconds:.0f}s > {settings.MAX_DATA_AGE_SECONDS}s).")

    return df_closed