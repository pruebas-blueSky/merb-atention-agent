"""Puente WhatsApp: recibe mensajes normalizados de n8n, mantiene una sesión del agente
desplegado por número de teléfono y devuelve la respuesta del agente."""

import json
import os
from contextlib import suppress
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from mistralai import agents

AGENT_NAME = os.environ.get("MERB_AGENT_NAME", "merb-atencion")
SESSIONS_FILE = Path(os.environ.get("MERB_SESSIONS_FILE", "sessions.json"))

app = FastAPI(title="MERB WhatsApp bridge")
agent = agents.Agent.load_from(agent_name=AGENT_NAME)


def load_sessions() -> dict[str, str]:
    with suppress(FileNotFoundError):
        return json.loads(SESSIONS_FILE.read_text())
    return {}


def save_sessions(sessions: dict[str, str]) -> None:
    SESSIONS_FILE.write_text(json.dumps(sessions))


class Mensaje(BaseModel):
    phone: str
    text: str
    message_id: str


class Resp(BaseModel):
    reply: str | None
    session_id: str


@app.post("/message", response_model=Resp)
async def message(msg: Mensaje) -> Resp:
    sessions = load_sessions()
    session_id = sessions.get(msg.phone)
    if not session_id:
        session = await agent.start_session(idempotency_key=f"wa:{msg.phone}:new")
        session_id = session.id
        sessions[msg.phone] = session_id
        save_sessions(sessions)
    session = agent.session(session_id)
    turn = await session.send_message(msg.text, idempotency_key=f"wa:{msg.message_id}")
    if not turn.started:
        return Resp(reply=None, session_id=session_id)
    state = await turn.result()
    match state:
        case agents.Completed(text=reply) if reply:
            return Resp(reply=reply, session_id=session_id)
        case agents.Failed():
            raise HTTPException(status_code=502, detail=f"El turno falló: {state!r}")
        case other:
            raise HTTPException(status_code=502, detail=f"Turno sin respuesta: {other!r}")


@app.post("/reset")
async def reset(msg: Mensaje) -> Resp:
    sessions = load_sessions()
    sid = sessions.pop(msg.phone, None)
    if sid:
        with suppress(agents.SessionNotFoundError):
            await agent.session(sid).cancel()
        save_sessions(sessions)
    return Resp(reply=None, session_id="")
