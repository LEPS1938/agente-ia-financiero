import { useCallback, useEffect, useRef, useState } from "react";

interface Portfolio {
  cash: number;
  position_qty: number;
  avg_entry_price: number;
  equity: number;
  status: string;
  stop_loss?: number;
  take_profit?: number;
  candles_held?: number;
  peak_equity?: number;
  loss_streak?: number;
  kill_switch?: number;
}

interface SubAgentVote {
  agente: string;
  voto: "COMPRAR" | "MANTENER" | "VENDER";
  confianza: number;
  razon: string;
}

interface Decision {
  id: number;
  timestamp?: string;
  candle_date: string;
  symbol: string;
  forecast: number;
  proposed_action: string;
  final_action: string;
  justification: string;
  risk_status: string;
  executed_qty?: number;
  price: number;
  fee?: number;
  equity_after: number;
  stop_loss?: number;
  take_profit?: number;
  kelly_fraction?: number;
  confidence?: number;
  agent_votes?: string;
  record_hash?: string;
}

interface Metrics {
  total_trades: number;
  wins: number;
  win_rate_pct: number;
  wilson_ci_95: [number, number];
  profit_factor: number;
  expectancy_usd: number;
  sharpe_ratio: number;
  max_drawdown_pct: number;
  breakeven_win_rate_pct: number;
  cost_per_side_pct: number;
}

interface AuditChain {
  valid: boolean;
  verified_records: number;
  latest_hash?: string;
}

interface ErrorLog {
  id: number;
  timestamp: string;
  error_type: string;
  detail: string;
}

interface Candle {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  sma20: number;
  vwap20: number;
  rsi14: number;
  atr14: number;
}

interface StrategyBench {
  return_pct: number;
  sharpe: number;
  max_dd_pct: number;
}

interface BacktestResult {
  ml_strategy: StrategyBench;
  baseline_buy_hold: StrategyBench;
  baseline_sma_cross: StrategyBench;
  baseline_random: StrategyBench;
  candles_evaluated: number;
}

const API_BASE = "http://localhost:8000/api";
const WS_URL = "ws://localhost:8000/ws/stream";

export function App() {
  const [apiKey, setApiKey] = useState("");
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [timeframe, setTimeframe] = useState("1d");
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [auditChain, setAuditChain] = useState<AuditChain | null>(null);
  const [errors, setErrors] = useState<ErrorLog[]>([]);
  const [candles, setCandles] = useState<Candle[]>([]);
  const [backtest, setBacktest] = useState<BacktestResult | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [lastTick, setLastTick] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [msg, setMsg] = useState("");

  const wsRef = useRef<WebSocket | null>(null);

  const applyStatePayload = useCallback((data: {
    symbol?: string;
    timeframe?: string;
    portfolio?: Portfolio;
    decisions?: Decision[];
    metrics?: Metrics;
    audit_chain?: AuditChain;
    errors?: ErrorLog[];
  }) => {
    if (data.symbol) setSymbol(data.symbol);
    if (data.timeframe) setTimeframe(data.timeframe);
    if (data.portfolio) setPortfolio(data.portfolio);
    if (Array.isArray(data.decisions)) setDecisions(data.decisions);
    if (data.metrics) setMetrics(data.metrics);
    if (data.audit_chain) setAuditChain(data.audit_chain);
    if (Array.isArray(data.errors)) setErrors(data.errors);
    setLastTick(new Date().toLocaleTimeString());
  }, []);

  const fetchState = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/state`);
      if (res.ok) {
        const data = await res.json();
        applyStatePayload(data);
      }
    } catch {
      setMsg("Error conectando con el backend FastAPI en puerto 8000.");
    }
  }, [applyStatePayload]);

  const fetchCandles = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/candles`);
      if (res.ok) {
        const data = await res.json();
        setCandles(data.candles || []);
        setBacktest(data.backtest || null);
      }
    } catch {
      // Silencioso si el endpoint aún no responde
    }
  }, []);

  useEffect(() => {
    fetchState();
    fetchCandles();

    let reconnectTimer: number | undefined;
    let isMounted = true;

    const connectWs = () => {
      try {
        const ws = new WebSocket(WS_URL);
        wsRef.current = ws;

        ws.onopen = () => {
          if (isMounted) setWsConnected(true);
        };

        ws.onmessage = (event) => {
          if (!isMounted) return;
          try {
            const parsed = JSON.parse(event.data);
            applyStatePayload(parsed);
          } catch {
            // Ignorar tramas malformadas
          }
        };

        ws.onclose = () => {
          if (!isMounted) return;
          setWsConnected(false);
          reconnectTimer = window.setTimeout(connectWs, 4000);
        };

        ws.onerror = () => {
          ws.close();
        };
      } catch {
        setWsConnected(false);
      }
    };

    connectWs();

    const fallbackPoll = window.setInterval(() => {
      if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
        fetchState();
      }
    }, 8000);

    return () => {
      isMounted = false;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      window.clearInterval(fallbackPoll);
      wsRef.current?.close();
    };
  }, [applyStatePayload, fetchCandles, fetchState]);

  const sendControl = async (newStatus: string) => {
    setMsg("");
    const res = await fetch(`${API_BASE}/control/${newStatus}`, {
      method: "POST",
      headers: { "X-API-Key": apiKey },
    });
    const data = await res.json();
    if (!res.ok) setMsg(`Error: ${data.detail}`);
    else {
      setMsg(data.message);
      fetchState();
    }
  };

  const toggleKillSwitch = async () => {
    setMsg("");
    const res = await fetch(`${API_BASE}/kill-switch`, {
      method: "POST",
      headers: { "X-API-Key": apiKey },
    });
    const data = await res.json();
    if (!res.ok) setMsg(`Error Kill Switch: ${data.detail}`);
    else {
      setMsg(data.message);
      fetchState();
    }
  };

  const runCycle = async () => {
    setLoading(true);
    setMsg("");
    try {
      const res = await fetch(`${API_BASE}/cycle/run`, {
        method: "POST",
        headers: { "X-API-Key": apiKey },
      });
      const data = await res.json();
      if (!res.ok) {
        setMsg(`Fallo en ciclo: ${data.detail}`);
      } else {
        const detail = data.cycle?.detail ? ` (${data.cycle.detail})` : "";
        setMsg(`Ciclo completado en ${data.latency_sec}s | Acción final: ${data.cycle?.final_action ?? "MANTENER"}${detail}`);
      }
      await Promise.all([fetchState(), fetchCandles()]);
    } catch (e: unknown) {
      const errorMsg = e instanceof Error ? e.message : "Error desconocido";
      setMsg(`Error de red: ${errorMsg}`);
    } finally {
      setLoading(false);
    }
  };

  const exportAudit = async (format: "json" | "csv") => {
    const res = await fetch(`${API_BASE}/audit/export`);
    if (!res.ok) return;
    const data = await res.json();
    let content = "";
    let mime = "application/json";
    if (format === "json") {
      content = JSON.stringify(data, null, 2);
    } else {
      mime = "text/csv";
      const rows: Decision[] = data.records || [];
      const header = "id,timestamp,candle_date,symbol,forecast,proposed_action,final_action,price,executed_qty,fee,equity_after,stop_loss,take_profit,kelly_fraction,record_hash";
      const lines = rows.map((r) =>
        [
          r.id,
          r.timestamp ?? "",
          r.candle_date,
          r.symbol,
          r.forecast,
          r.proposed_action,
          r.final_action,
          r.price,
          r.executed_qty ?? 0,
          r.fee ?? 0,
          r.equity_after,
          r.stop_loss ?? 0,
          r.take_profit ?? 0,
          r.kelly_fraction ?? 0,
          r.record_hash ?? ""
        ].join(",")
      );
      content = [header, ...lines].join("\n");
    }
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `bitacora_auditoria_${symbol}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const lastDecision = decisions[0];
  let parsedVotes: SubAgentVote[] = [];
  if (lastDecision?.agent_votes) {
    try {
      const arr = JSON.parse(lastDecision.agent_votes);
      if (Array.isArray(arr)) parsedVotes = arr;
    } catch {
      parsedVotes = [];
    }
  }

  const latestCandle = candles[candles.length - 1];
  const peakEq = portfolio?.peak_equity ?? portfolio?.equity ?? 50000;
  const activeSL = portfolio?.stop_loss ?? 0;
  const activeTP = portfolio?.take_profit ?? 0;

  const renderActionTag = (action: string) => {
    if (action === "COMPRAR") return <span className="tag tag-buy">COMPRAR</span>;
    if (action === "VENDER") return <span className="tag tag-sell">VENDER</span>;
    return <span className="tag tag-hold">MANTENER</span>;
  };

  const renderCandleChart = () => {
    if (candles.length === 0) {
      return <p className="kpi-sub">Esperando velas cerradas de {symbol} (verifica que backend/main.py esté actualizado)...</p>;
    }
    const width = 680;
    const height = 240;
    const padX = 46;
    const padY = 20;

    const allPrices = candles.flatMap((c) => [c.high, c.low, c.sma20 || c.close, c.vwap20 || c.close]);
    if (activeSL > 0) allPrices.push(activeSL);
    if (activeTP > 0) allPrices.push(activeTP);

    const minP = Math.min(...allPrices) * 0.998;
    const maxP = Math.max(...allPrices) * 1.002;
    const rangeP = maxP - minP || 1;

    const toY = (p: number) => padY + ((maxP - p) / rangeP) * (height - 2 * padY);
    const stepX = (width - padX - 16) / candles.length;

    const smaPoints = candles
      .map((c, i) => `${padX + i * stepX + stepX / 2},${toY(c.sma20 || c.close)}`)
      .join(" ");
    const vwapPoints = candles
      .map((c, i) => `${padX + i * stepX + stepX / 2},${toY(c.vwap20 || c.close)}`)
      .join(" ");

    return (
      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: "100%", height: "auto", display: "block" }}>
        {[0, 0.25, 0.5, 0.75, 1].map((t, idx) => {
          const val = minP + t * rangeP;
          const y = toY(val);
          return (
            <g key={idx}>
              <line x1={padX} y1={y} x2={width - 10} y2={y} stroke="#1e293b" strokeWidth="1" />
              <text x={4} y={y + 3} fill="#64748b" fontSize="9.5" fontFamily="monospace">
                {val.toFixed(0)}
              </text>
            </g>
          );
        })}

        {candles.map((c, i) => {
          const cx = padX + i * stepX + stepX / 2;
          const isUp = c.close >= c.open;
          const color = isUp ? "#10b981" : "#ef4444";
          const yHigh = toY(c.high);
          const yLow = toY(c.low);
          const yTop = toY(Math.max(c.open, c.close));
          const bodyH = Math.max(2, Math.abs(toY(c.open) - toY(c.close)));
          const barW = Math.max(4, stepX * 0.56);

          return (
            <g key={c.date + i}>
              <line x1={cx} y1={yHigh} x2={cx} y2={yLow} stroke={color} strokeWidth="1.2" />
              <rect x={cx - barW / 2} y={yTop} width={barW} height={bodyH} fill={color} rx="1" />
              {i % 5 === 0 && (
                <text x={cx - 12} y={height - 4} fill="#64748b" fontSize="9" fontFamily="monospace">
                  {c.date}
                </text>
              )}
            </g>
          );
        })}

        <polyline fill="none" stroke="#3b82f6" strokeWidth="1.6" points={smaPoints} />
        <polyline fill="none" stroke="#f59e0b" strokeWidth="1.4" strokeDasharray="3,3" points={vwapPoints} />

        {activeSL > 0 && (
          <line x1={padX} y1={toY(activeSL)} x2={width - 10} y2={toY(activeSL)} stroke="#ef4444" strokeWidth="1.3" strokeDasharray="5,4" />
        )}
        {activeTP > 0 && (
          <line x1={padX} y1={toY(activeTP)} x2={width - 10} y2={toY(activeTP)} stroke="#10b981" strokeWidth="1.3" strokeDasharray="5,4" />
        )}
      </svg>
    );
  };

  // Diagrama gráfico SVG de la Arquitectura de Red Neuronal (MLP / LSTM + Calibración)
  const renderNeuralNetDiagram = () => (
    <svg viewBox="0 0 920 220" style={{ width: "100%", height: "auto", display: "block" }}>
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#64748b" />
        </marker>
      </defs>

      {/* Capa 1: Input Features */}
      <rect x="14" y="22" width="165" height="176" rx="10" fill="#1a2333" stroke="#3b82f6" strokeWidth="1.5" />
      <text x="96" y="44" textAnchor="middle" fill="#93c5fd" fontSize="11" fontWeight="bold">1. INPUT LAYER (X_t)</text>
      <text x="96" y="62" textAnchor="middle" fill="#94a3b8" fontSize="9.5">20 Rezagos (Lag_1..20)</text>
      <text x="96" y="78" textAnchor="middle" fill="#94a3b8" fontSize="9.5">RSI(14) · MACD · ATR(14)</text>
      <text x="96" y="94" textAnchor="middle" fill="#94a3b8" fontSize="9.5">Dist. SMA20 · VWAP20</text>
      <rect x="28" y="112" width="137" height="32" rx="6" fill="#0b0f17" stroke="#263247" />
      <text x="96" y="132" textAnchor="middle" fill="#34d399" fontSize="9.5" fontFamily="monospace">StandardScaler (Fold)</text>
      <text x="96" y="168" textAnchor="middle" fill="#64748b" fontSize="9">Solo velas cerradas (t-1)</text>
      <text x="96" y="182" textAnchor="middle" fill="#64748b" fontSize="9">Sin data leakage</text>

      <line x1="179" y1="110" x2="212" y2="110" stroke="#64748b" strokeWidth="1.5" markerEnd="url(#arrow)" />

      {/* Capa 2: Hidden Layers (MLP / LSTM) */}
      <rect x="216" y="22" width="185" height="176" rx="10" fill="#1a2333" stroke="#06b6d4" strokeWidth="1.5" />
      <text x="308" y="44" textAnchor="middle" fill="#67e8f9" fontSize="11" fontWeight="bold">2. RED NEURONAL (PyTorch)</text>
      <rect x="232" y="58" width="153" height="34" rx="6" fill="#0b0f17" stroke="#06b6d4" strokeOpacity="0.5" />
      <text x="308" y="74" textAnchor="middle" fill="#f1f5f9" fontSize="10" fontWeight="600">Hidden 1: Dense / LSTM (128)</text>
      <text x="308" y="86" textAnchor="middle" fill="#94a3b8" fontSize="8.5">ReLU + Dropout (p=0.2)</text>

      <rect x="232" y="102" width="153" height="34" rx="6" fill="#0b0f17" stroke="#06b6d4" strokeOpacity="0.5" />
      <text x="308" y="118" textAnchor="middle" fill="#f1f5f9" fontSize="10" fontWeight="600">Hidden 2: Dense (64)</text>
      <text x="308" y="130" textAnchor="middle" fill="#94a3b8" fontSize="8.5">ReLU + L2 Weight Decay</text>

      <text x="308" y="162" textAnchor="middle" fill="#94a3b8" fontSize="9">Optimizador: Adam (lr=5e-4)</text>
      <text x="308" y="178" textAnchor="middle" fill="#94a3b8" fontSize="9">Validación Walk-Forward + Gap</text>

      <line x1="401" y1="110" x2="434" y2="110" stroke="#64748b" strokeWidth="1.5" markerEnd="url(#arrow)" />

      {/* Capa 3: Output & Calibration */}
      <rect x="438" y="22" width="165" height="176" rx="10" fill="#1a2333" stroke="#10b981" strokeWidth="1.5" />
      <text x="520" y="44" textAnchor="middle" fill="#6ee7b7" fontSize="11" fontWeight="bold">3. SALIDA Y CALIBRACIÓN</text>
      <rect x="452" y="58" width="137" height="36" rx="6" fill="#0b0f17" stroke="#10b981" strokeOpacity="0.5" />
      <text x="520" y="75" textAnchor="middle" fill="#f1f5f9" fontSize="10" fontWeight="600">Output Lineal: E[r_t+1]</text>
      <text x="520" y="88" textAnchor="middle" fill="#94a3b8" fontSize="8.5">Retorno esperado continuo</text>

      <rect x="452" y="104" width="137" height="42" rx="6" fill="#0b0f17" stroke="#10b981" strokeOpacity="0.5" />
      <text x="520" y="121" textAnchor="middle" fill="#34d399" fontSize="10" fontWeight="600">Sigmoide σ(1.5·z)</text>
      <text x="520" y="135" textAnchor="middle" fill="#94a3b8" fontSize="8.5">P(Subida) · Brier Calibrado</text>

      <text x="520" y="170" textAnchor="middle" fill="#94a3b8" fontSize="9">Umbral entrada: P ≥ 0.56</text>
      <text x="520" y="184" textAnchor="middle" fill="#94a3b8" fontSize="9">Supera 3 baselines netos</text>

      <line x1="603" y1="110" x2="636" y2="110" stroke="#64748b" strokeWidth="1.5" markerEnd="url(#arrow)" />

      {/* Capa 4: Multi-Agent + Risk Veto */}
      <rect x="640" y="22" width="265" height="176" rx="10" fill="#1a2333" stroke="#f59e0b" strokeWidth="1.5" />
      <text x="772" y="44" textAnchor="middle" fill="#fcd34d" fontSize="11" fontWeight="bold">4. COMITÉ IA + VETO DE RIESGO</text>
      <text x="772" y="64" textAnchor="middle" fill="#f1f5f9" fontSize="9.5">Comité Ponderado (Qwen2.5-14B, T=0)</text>
      <text x="772" y="79" textAnchor="middle" fill="#94a3b8" fontSize="9">Técnico (35%) · Quant ML (40%) · Riesgo (25%)</text>

      <rect x="656" y="94" width="233" height="52" rx="6" fill="#0b0f17" stroke="#ef4444" strokeOpacity="0.7" />
      <text x="772" y="112" textAnchor="middle" fill="#fca5a5" fontSize="10" fontWeight="bold">MOTOR DETERMINISTA (VETO DURO)</text>
      <text x="772" y="126" textAnchor="middle" fill="#cbd5e1" fontSize="8.8">SL=1.5×ATR · TP=2.2×ATR · RR_neto ≥ 1.0</text>
      <text x="772" y="139" textAnchor="middle" fill="#cbd5e1" fontSize="8.8">Quarter-Kelly (≤50%) · Solo Paper Long-Only</text>

      <text x="772" y="172" textAnchor="middle" fill="#34d399" fontSize="9.5" fontFamily="monospace">→ Bitácora SHA-256 Encadenada</text>
    </svg>
  );

  return (
    <div className="dashboard">
      <header className="topbar">
        <div className="title-group">
          <h1>
            Terminal Cuantitativa IA <span className="badge badge-live">SOLO SIMULACIÓN (PAPER)</span>
          </h1>
          <p className="subtitle">
            Arquitectura Desacoplada · Red Neuronal MLP/LSTM · Multi-Agente Ponderado · Riesgo Determinista ATR/Kelly
          </p>
        </div>
        <div className="badges">
          <span className={`badge ${wsConnected ? "badge-live" : "badge-warn"}`}>
            {wsConnected ? `● LIVE WS (${lastTick})` : "◐ POLLING RESPALDO"}
          </span>
          {auditChain && (
            <span className={`badge ${auditChain.valid ? "badge-live" : "badge-danger"}`}>
              {auditChain.valid
                ? `SHA-256 ÍNTEGRO (${auditChain.verified_records})`
                : "ALERTA HASH CORRUPTO"}
            </span>
          )}
          <span className="badge">
            {symbol} · {timeframe}
          </span>
        </div>
      </header>

      <section className="control-bar">
        <div className="control-inputs">
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder="Ingresa AGENT_API_KEY"
          />
          <button onClick={() => sendControl("RUNNING")}>▶ Iniciar</button>
          <button onClick={() => sendControl("PAUSED")}>⏸ Pausar</button>
          <button onClick={() => sendControl("STOPPED")}>⏹ Detener</button>
          <button className="btn-primary" onClick={runCycle} disabled={loading}>
            {loading ? "Analizando mercado..." : "⚡ Ejecutar Ciclo Ahora"}
          </button>
        </div>
        <div className="control-inputs">
          <button
            className={portfolio?.kill_switch === 1 ? "btn-kill-active" : "btn-kill"}
            onClick={toggleKillSwitch}
          >
            {portfolio?.kill_switch === 1 ? "🚨 REARMAR KILL SWITCH" : "🛑 KILL SWITCH"}
          </button>
          <button onClick={() => exportAudit("csv")}>⬇ CSV Auditoría</button>
          <button onClick={() => exportAudit("json")}>⬇ JSON Auditoría</button>
        </div>
      </section>

      {msg && <div className="alert-banner">{msg}</div>}

      {portfolio && (
        <section className="kpi-grid">
          <div className="card">
            <div className="kpi-label">Estado del Motor</div>
            <div className="kpi-value">{portfolio.kill_switch === 1 ? "BLOQUEADO" : portfolio.status}</div>
            <div className="kpi-sub">
              Racha pérdidas: {portfolio.loss_streak ?? 0} | Velas pos: {portfolio.candles_held ?? 0}
            </div>
          </div>
          <div className="card">
            <div className="kpi-label">Patrimonio Total</div>
            <div className="kpi-value">
              ${(portfolio.equity ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </div>
            <div className="kpi-sub">
              Pico máximo: ${peakEq.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </div>
          </div>
          <div className="card">
            <div className="kpi-label">Efectivo Disponible</div>
            <div className="kpi-value">
              ${(portfolio.cash ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </div>
            <div className="kpi-sub">Posición: {portfolio.position_qty ?? 0} {symbol.replace("USDT", "")}</div>
          </div>
          <div className="card">
            <div className="kpi-label">Protección Activa (SL / TP)</div>
            <div className="kpi-value" style={{ fontSize: "1.1rem" }}>
              {(portfolio.position_qty ?? 0) > 0
                ? `$${activeSL} / $${activeTP}`
                : "Sin exposición"}
            </div>
            <div className="kpi-sub">
              {(portfolio.position_qty ?? 0) > 0
                ? `Entrada promedio: $${portfolio.avg_entry_price ?? 0}`
                : "Solo Long (Spot sin margen)"}
            </div>
          </div>
        </section>
      )}

      <section className="main-grid">
        <div className="card">
          <div className="card-header">
            <span className="card-title">Velas Cerradas OHLCV e Indicadores ({symbol})</span>
            {latestCandle && (
              <span className="kpi-sub mono">
                Cierre: ${latestCandle.close} | RSI(14): {latestCandle.rsi14} | ATR(14): ${latestCandle.atr14}
              </span>
            )}
          </div>
          {renderCandleChart()}
          <div className="kpi-sub" style={{ marginTop: "8px", display: "flex", gap: "16px", flexWrap: "wrap" }}>
            <span style={{ color: "#3b82f6" }}>― SMA 20</span>
            <span style={{ color: "#f59e0b" }}>--- VWAP 20</span>
            <span style={{ color: "#ef4444" }}>--- Stop Loss (1.5×ATR)</span>
            <span style={{ color: "#10b981" }}>--- Take Profit (2.2×ATR)</span>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Comité Multi-Agente y Veto de Riesgo</span>
            {lastDecision && renderActionTag(lastDecision.final_action)}
          </div>

          {lastDecision ? (
            <>
              <p className="kpi-sub" style={{ marginBottom: "10px" }}>
                <strong>Vela:</strong> {lastDecision.candle_date} · <strong>Pronóstico ML:</strong>{" "}
                {((lastDecision.forecast ?? 0) * 100).toFixed(3)}% · <strong>Kelly:</strong>{" "}
                {((lastDecision.kelly_fraction ?? 0) * 100).toFixed(1)}%
              </p>

              {parsedVotes.length > 0 ? (
                parsedVotes.map((v, i) => (
                  <div className="vote-item" key={i}>
                    <div className="vote-top">
                      <span>{v.agente}</span>
                      <span>
                        {renderActionTag(v.voto)} ({Math.round((v.confianza ?? 0) * 100)}%)
                      </span>
                    </div>
                    <div className="vote-reason">{v.razon}</div>
                  </div>
                ))
              ) : (
                <div className="vote-item">
                  <div className="vote-top">
                    <span>Propuesta Consenso IA</span>
                    {renderActionTag(lastDecision.proposed_action)}
                  </div>
                  <div className="vote-reason">{lastDecision.justification}</div>
                </div>
              )}

              <div className="vote-item" style={{ borderColor: "rgba(59, 130, 246, 0.5)" }}>
                <div className="vote-top">
                  <span>Auditoría Motor Riesgo Determinista</span>
                  <span className="mono" style={{ fontSize: "0.75rem", color: "#93c5fd" }}>
                    SL: ${lastDecision.stop_loss ?? 0} | TP: ${lastDecision.take_profit ?? 0}
                  </span>
                </div>
                <div className="vote-reason">{lastDecision.risk_status}</div>
              </div>
            </>
          ) : (
            <p className="kpi-sub">Ejecuta un ciclo para observar la deliberación de los agentes.</p>
          )}
        </div>
      </section>

      <section className="card" style={{ marginBottom: "18px" }}>
        <div className="card-header">
          <span className="card-title">Arquitectura Gráfica de la Red Neuronal y Pipeline de Decisión</span>
          <span className="kpi-sub">PyTorch (MLP / LSTM) · Calibración Probabilística · Veto Determinista</span>
        </div>
        {renderNeuralNetDiagram()}
      </section>

      <section className="main-grid">
        <div className="card">
          <div className="card-header">
            <span className="card-title">Métricas Financieras y Estadísticas (Con Costos)</span>
            {metrics && (
              <span className="kpi-sub">
                Costo/lado: {metrics.cost_per_side_pct}% · Acierto equilibrio: {metrics.breakeven_win_rate_pct}%
              </span>
            )}
          </div>
          {metrics ? (
            <div className="metrics-grid">
              <div className="metric-box">
                <span>Win Rate (IC 95% Wilson)</span>
                <strong>
                  {metrics.win_rate_pct}% ({metrics.wilson_ci_95[0]}%–{metrics.wilson_ci_95[1]}%)
                </strong>
              </div>
              <div className="metric-box">
                <span>Profit Factor</span>
                <strong>{metrics.profit_factor}</strong>
              </div>
              <div className="metric-box">
                <span>Expectativa / Op.</span>
                <strong>${metrics.expectancy_usd}</strong>
              </div>
              <div className="metric-box">
                <span>Ratio Sharpe</span>
                <strong>{metrics.sharpe_ratio}</strong>
              </div>
              <div className="metric-box">
                <span>Drawdown Máximo</span>
                <strong>{metrics.max_drawdown_pct}%</strong>
              </div>
              <div className="metric-box">
                <span>Operaciones Cerradas</span>
                <strong>
                  {metrics.wins} / {metrics.total_trades}
                </strong>
              </div>
            </div>
          ) : (
            <p className="kpi-sub">Sin métricas calculadas aún.</p>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Validación Walk-Forward vs 3 Líneas Base</span>
            {backtest && <span className="kpi-sub">{backtest.candles_evaluated} velas netas</span>}
          </div>
          {backtest ? (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Estrategia</th>
                    <th>Retorno Neto</th>
                    <th>Sharpe</th>
                    <th>Max DD</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><strong>Modelo ML + Filtros</strong></td>
                    <td><strong>{backtest.ml_strategy.return_pct}%</strong></td>
                    <td>{backtest.ml_strategy.sharpe}</td>
                    <td>{backtest.ml_strategy.max_dd_pct}%</td>
                  </tr>
                  <tr>
                    <td>Baseline 1: Buy &amp; Hold</td>
                    <td>{backtest.baseline_buy_hold.return_pct}%</td>
                    <td>{backtest.baseline_buy_hold.sharpe}</td>
                    <td>{backtest.baseline_buy_hold.max_dd_pct}%</td>
                  </tr>
                  <tr>
                    <td>Baseline 2: Cruce SMA20</td>
                    <td>{backtest.baseline_sma_cross.return_pct}%</td>
                    <td>{backtest.baseline_sma_cross.sharpe}</td>
                    <td>{backtest.baseline_sma_cross.max_dd_pct}%</td>
                  </tr>
                  <tr>
                    <td>Baseline 3: Aleatorio</td>
                    <td>{backtest.baseline_random.return_pct}%</td>
                    <td>{backtest.baseline_random.sharpe}</td>
                    <td>{backtest.baseline_random.max_dd_pct}%</td>
                  </tr>
                </tbody>
              </table>
            </div>
          ) : (
            <p className="kpi-sub">Calculando comparativa fuera de muestra...</p>
          )}
        </div>
      </section>

      <section className="card" style={{ marginBottom: "18px" }}>
        <div className="card-header">
          <span className="card-title">Bitácora Inmutable de Decisiones (Hash Encadenado SHA-256)</span>
          <span className="kpi-sub mono">
            Último hash: {auditChain?.latest_hash ? `${auditChain.latest_hash.slice(0, 16)}...` : "GENESIS"}
          </span>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Vela UTC</th>
                <th>Precio</th>
                <th>Pronóstico</th>
                <th>Comité IA</th>
                <th>Decisión Final</th>
                <th>SL / TP</th>
                <th>Kelly</th>
                <th>Riesgo Determinista</th>
                <th>Patrimonio</th>
                <th>Hash SHA-256</th>
              </tr>
            </thead>
            <tbody>
              {decisions.map((d) => (
                <tr key={d.id}>
                  <td className="mono">{d.candle_date}</td>
                  <td className="mono">${(d.price ?? 0).toFixed(2)}</td>
                  <td className="mono">{((d.forecast ?? 0) * 100).toFixed(3)}%</td>
                  <td>{renderActionTag(d.proposed_action)}</td>
                  <td>{renderActionTag(d.final_action)}</td>
                  <td className="mono">
                    {(d.stop_loss ?? 0) > 0 ? `$${d.stop_loss} / $${d.take_profit}` : "-"}
                  </td>
                  <td className="mono">{(d.kelly_fraction ?? 0) > 0 ? `${((d.kelly_fraction ?? 0) * 100).toFixed(1)}%` : "-"}</td>
                  <td>{d.risk_status}</td>
                  <td className="mono">${(d.equity_after ?? 0).toFixed(2)}</td>
                  <td className="mono" title={d.record_hash}>
                    {d.record_hash ? `${d.record_hash.slice(0, 10)}…` : "LEGACY"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {errors.length > 0 && (
        <section className="card">
          <div className="card-header">
            <span className="card-title">Bitácora de Errores y Respaldos Controlados</span>
          </div>
          <ul className="error-list">
            {errors.map((err) => (
              <li key={err.id}>
                <strong className="mono">[{err.timestamp}] {err.error_type}:</strong> {err.detail}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

export default App;