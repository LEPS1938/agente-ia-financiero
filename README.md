# Agente de IA Financiero con LLM Local (Modo Paper Trading)

Implementación del Proyecto Final conforme al *Protocolo de Deep Learning para Finanzas (Secciones 14, 15 y 16)*.

## 🏗️ Arquitectura y Tecnologías Utilizadas

* **User Interface (UI):** React 18 + TypeScript + Vite (`frontend/`). Muestra activo, fecha de vela, pronóstico, indicadores, acción propuesta, justificación breve, estado del motor de riesgo, posición, patrimonio y controles de inicio, pausa y detención.
* **Backend y Gateway Autenticado:** Python 3.10+ y FastAPI (`backend/`). Protege los endpoints de control y ejecución del LLM local mediante autenticación `X-API-Key` en el servidor.
* **Motor LLM Local:** Ollama ejecutando `llama3.1` localmente sin inferencia en la nube, restringido a respuestas JSON estructuradas.
* **Modelo Predictivo:** Red neuronal entrenada en NVIDIA T4 (Capítulos 7-11) y escalador ajustado únicamente con datos de entrenamiento (`models_artifacts/`).
* **Datos de Mercado y Simulador Paper:** Consumo de velas cerradas de MEXC / API del curso y simulación en modo Paper (capital inicial 50,000, comisión 0.0%, sin apalancamiento ni ventas en corto, persistencia en SQLite).

## 🚀 Instalación y Ejecución

1. **Preparar el modelo local en Ollama:**
   ```bash
   ollama pull llama3.1