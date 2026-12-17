# MERB Atención — Agente conversacional (Mistral Agents SDK)

Agente de atención por WhatsApp para MERB Laboratorios, construido con el Agent SDK
de Mistral (`mistralai-agents`) para desplegarse como **despliegue gestionado** en
Mistral Cloud. Diferencia clientes y vendedores, y valida la cantidad mínima de
compra en código determinista (no en el LLM).

## Estructura

- `main.py` — el agente `merb-atencion` (modelo `mistral-small-latest`) y sus herramientas.
- `tools.py` — herramientas: `verificar_contacto`, `listar_productos`, `agregar_producto`
  (validación de mínimos), `ver_borrador`, `quitar_producto`, `confirmar_orden`,
  `consultar_orden`, `registrar_ubicacion`, `transferir_a_asesor`.
- `rules.py` — reglas de negocio puras (cantidad mínima, venta por grupos, stock).
- `tests/test_rules.py` — pruebas unitarias (`python -m unittest discover -s tests`).
- `bridge/bridge.py` — sidecar HTTP (FastAPI) que n8n llama: mantiene una sesión del
  agente desplegado por número de teléfono y devuelve la respuesta.
- `Dockerfile` — imagen del despliegue gestionado (generada según la guía oficial).

## Variables de entorno

| Variable | Uso |
| --- | --- |
| `MERB_PG_DSN` | Conexión Postgres del CRM (products, clients, users, route_product_min_quantities). |
| `MERB_ACTIONS_URL` | Webhook de acciones: `https://n8n.merblaboratorios.com/webhook/merb-agent-action` |
| `MERB_ACTIONS_TOKEN` | Opcional: token Bearer para el webhook de acciones. |
| `MISTRAL_API_KEY` | Solo para ejecución local; el despliegue gestionado usa service account. |

## Desplegar (resumen)

```bash
uv sync                                   # genera uv.lock
python -m unittest discover -s tests       # pruebas en verde
git init && git add . && git commit -m "Agente MERB Atencion"
git remote add origin git@github.com:<tu-usuario>/merb-atencion-agent.git
git push -u origin main
mistral agents deploy                     # construye el Dockerfile desde el commit pusheado
```

Configura `MERB_PG_DSN` y `MERB_ACTIONS_URL` como variables del despliegue en
Mistral Studio (nunca en el repo).

## Puente WhatsApp (n8n + sidecar)

1. En n8n ya están creados **"MERB ATENCIÓN – PUENTE AGENTE"** (webhook
   `merb-agent-whatsapp`) y **"MERB ATENCIÓN – ACCIONES AGENTE"** (webhook
   `merb-agent-action`). Verifica el `instanceName` (`MERB`) del nodo
   "Enviar respuesta" y publícalos cuando toca.
2. El sidecar corre en el mismo servidor que n8n:

```bash
cd bridge
uv venv && source .venv/bin/activate
uv pip install fastapi uvicorn "mistralai-agents>=1.2.1,<1.3" pydantic
MERB_AGENT_NAME=merb-atencion MISTRAL_API_KEY=... uvicorn bridge:app --host 127.0.0.1 --port 8788
```

3. Apunta el webhook de Evolution API al path `merb-agent-whatsapp` cuando el
   agente esté probado (el workflow maestro actual queda intacto y puede volver
   a activarse en cualquier momento).

## Interactuar desde Vibe

```bash
mistral agents chat merb-atencion
```

El deploy también devuelve un enlace directo `chat.mistral.ai/managed-agents/merb-atencion`.
Las sesiones de cada teléfono se ven en Mistral Studio → Agent sessions.
