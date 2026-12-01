# Agente IA Cuantitativo Multi-Agente (Modo Paper Trading)

Sistema financiero autónomo, auditado y desacoplado para negociación simulada (**Paper Trading**) sobre el par **BTCUSDT** en mercado spot (*Long-Only*), desarrollado conforme al *Protocolo de Deep Learning para Finanzas*.

> **Aviso de Seguridad Operativa:** Este sistema opera exclusivamente en modo simulación (`PAPER_MODE=true`). Bloquea por código cualquier endpoint de ejecución real, prohíbe ventas en corto o apalancamiento y somete toda propuesta de IA a un motor de riesgo determinista con veto vinculante.

---

## Estructura del Repositorio

```text
agente-ia-local/
├── backend/
│   ├── main.py              # Gateway FastAPI, autenticación X-API-Key y WebSocket (/ws/stream)
│   ├── config.py            # Configuración centralizada y validación estricta anti-entorno real
│   ├── market_api.py        # Ingesta de velas cerradas OHLCV (MEXC API) con reintentos y control de frescura
│   ├── predictor.py         # Indicadores técnicos (RSI, MACD, BB, VWAP, ATR), inferencia PyTorch y backtest
│   ├── llm_agent.py         # Comité Multi-Agente ponderado (Ollama T=0) + respaldo determinista
│   ├── risk_engine.py       # Motor de riesgo determinista (SL/TP por ATR, Quarter-Kelly, Wilson, Kill Switch)
│   ├── paper_engine.py      # Simulador de ejecución con costos (comisión + spread + slippage) y métricas
│   ├── database.py          # Persistencia SQLite e integridad de bitácora con hash encadenado SHA-256
│   └── test_controls.py     # Suite de pruebas automatizadas con pytest
├── frontend/
│   └── src/
│       ├── App.tsx          # Terminal cuantitativa, gráfico SVG de velas/SL/TP y diagrama neuronal
│       └── index.css        # Estilos de interfaz oscura responsiva
├── models_artifacts/        # Artefactos entrenados (modelo_final.pt y scaler.joblib)
├── .env.example             # Plantilla de variables de entorno sin credenciales
└── README.md                # Documentación técnica y guía de despliegue
```

---

## Arquitectura del Sistema

```text
+---------------------------+       HTTP (X-API-Key) / WS       +------------------------------------------+
|   Frontend (React + TS)   | <-------------------------------> |         Backend Gateway (FastAPI)        |
|  - Terminal Cuantitativa  |     /ws/stream (Tiempo Real)      |  - Autenticación y Bloqueo Anti-Real     |
|  - Gráfico Velas + SL/TP  |     /api/cycle/run                |  - Ingesta Velas Cerradas (MEXC API)     |
|  - Votación Comité IA     |     /api/kill-switch              |  - Indicadores (RSI, MACD, BB, VWAP, ATR)|
|  - Kill Switch & Auditoría|     /api/audit/export             |  - Inferencia PyTorch + Calibración      |
+---------------------------+                                   +--------------------+---------------------+
                                                                                     |
                        +------------------------------------------------------------+---------------------+
                        v                                                                                  v
+-----------------------------------------------+                                  +---------------------------------------+
|        Comité Multi-Agente (Ollama LLM)       |                                  |    Motor de Riesgo Determinista       |
|  - Modelo: qwen2.5-coder:14b (Temperature=0)  |                                  |  - Veto vinculante sobre el LLM       |
|  - Agente Técnico (35%) + Quant ML (40%)      | ---- Propuesta JSON Estricta --> |  - SL (1.5×ATR) y TP (2.2×ATR)        |
|  - Agente Riesgo Macro (25%)                  |                                  |  - Quarter-Kelly (≤50%) + Wilson 95%  |
|  - Respaldo determinista si falla el servidor |                                  |  - Costos: Comisión + Spread + Slippage |
+-----------------------------------------------+                                  +-------------------+-------------------+
                                                                                                       v
                                                                                   +---------------------------------------+
                                                                                   |   Persistencia Inmutable (SQLite)     |
                                                                                   |  - Bitácora con Hash SHA-256 encadenado|
                                                                                   |  - Control de duplicados por vela     |
                                                                                   +---------------------------------------+
```

### Arquitectura de la Red Neuronal y Validación ML/DL
* **Entrada ($X_t$):** 20 rezagos de rendimiento (`Lag_1` a `Lag_20`) e indicadores técnicos normalizados mediante `StandardScaler` ajustado exclusivamente dentro de cada partición de entrenamiento (*sin fuga de datos*).
* **Topología (PyTorch):** Capa oculta 1 (`Dense/LSTM`, 128 unidades, `ReLU`, `Dropout p=0.2`) $\rightarrow$ Capa oculta 2 (`Dense`, 64 unidades, `ReLU`, regularización L2) $\rightarrow$ Salida lineal continua $E[r_{t+1}]$.
* **Calibración y Evaluación:** Transformación sigmoide $\sigma(1.5z)$ para estimar $P(\text{subida} > \text{costos})$ calibrada mediante *Brier Score*, validada con esquema *Walk-Forward* con embargo temporal frente a 3 líneas base (*Buy & Hold*, *Cruce SMA20* y *Aleatorio*).

---

## Estrategia y Gestión de Riesgo (*Long-Only* Spot)

* **Justificación *Long-Only*:** El mercado spot de criptoactivos (`BTCUSDT`) presenta asimetría positiva a mediano plazo y costos/restricciones estructurales en posiciones cortas; operar exclusivamente en largo elimina el riesgo de liquidación por margen y respeta la operación spot sin apalancamiento.
* **Prevención de Fuga de Datos (*No Data Leakage*):** Todas las decisiones se calculan exclusivamente sobre **velas cerradas** (`close_time < now_utc`) y cada vela se marca en SQLite (`processed_candles`) para evitar ejecuciones duplicadas.
* **Orden de Prioridad en Salidas:** 1) Stop Loss ($1.5 \times \text{ATR}_{14}$), 2) Take Profit ($2.2 \times \text{ATR}_{14}$), 3) Tiempo máximo en posición (`MAX_HOLD_CANDLES`), 4) Señal contraria del comité.

| Parámetro de Gobernanza | Regla / Valor | Propósito |
| :--- | :--- | :--- |
| **Exposición Máxima** | `MAX_EXPOSURE_PCT = 50%` | Limita el capital comprometido por operación |
| **Dimensionamiento** | `Quarter-Kelly` ($\le 0.50$) | Calculado sobre la cota inferior de Wilson (IC 95%) |
| **Stop Loss / Take Profit** | $1.5 \times \text{ATR}_{14}$ / $2.2 \times \text{ATR}_{14}$ | Exige relación Riesgo/Beneficio neta $\ge 1.0$ tras costos |
| **Costos por Lado** | Comisión (`0.10%`) + Spread + Slippage | Modelado realista de fricción de mercado |
| **Límite Pérdida Diaria** | `MAX_DAILY_LOSS_PCT = 5%` | Bloquea nuevas entradas si el patrimonio cae del 95% |
| **Drawdown / Racha** | `MAX_DRAWDOWN = 10%` / `3 pérdidas` | Detiene operación ante deterioro estadístico |
| **Kill Switch** | Control manual inmediato en UI/API | Bloqueo de emergencia con rearme explícito |

---

## Instalación y Arranque Rápido

### 1. Configuración de Variables de Entorno
Copia la plantilla `.env.example` hacia `.env` (nunca subas `.env` ni certificados `.crt` al repositorio):
```bash
cp .env.example .env
```
*(Si no cuentas con clave para el servidor Ollama remoto, deja `OLLAMA_API_KEY=MOCK` para ejecutar con el respaldo determinista).*

### 2. Instalación de Dependencias
```bash
# Backend
python -m venv venv
.\venv\Scripts\Activate.ps1   # En Linux/Mac: source venv/bin/activate
pip install fastapi uvicorn websockets requests pandas numpy joblib torch pydantic python-dotenv pytest httpx

# Frontend
cd frontend && npm install && cd ..
```

### 3. Ejecución (Backend + Frontend)
**Terminal 1 (Backend FastAPI + WebSocket):**
```bash
uvicorn backend.main:app --reload --port 8000
```

**Terminal 2 (Frontend React + Vite):**
```bash
cd frontend && npm run dev
```
Abre `http://localhost:5173`, ingresa tu `AGENT_API_KEY`, presiona **Iniciar** y ejecuta ciclos con **Ejecutar Ciclo Ahora**.

---

## Pruebas Automatizadas y Auditoría

Ejecuta la suite de validación de controles de seguridad, bloqueo de ventas en corto, límite de pérdida diaria y *Kill Switch*:
```bash
pytest backend/test_controls.py -v
```

Verifica el build de producción del frontend (compilación y chequeo estricto de tipos TypeScript):
```bash
cd frontend && npm run build
```

![Terminal Cuantitativa IA](ssbotia.png)
![Arquitectura Gráfica de la Red Neuronal y Pipeline de Decisión](ssmodelo.png)