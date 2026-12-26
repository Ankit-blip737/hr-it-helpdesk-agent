"""HTTP API and web UI for the HR/IT helpdesk agent.

    uvicorn app.main:app --reload

Endpoints
    GET  /                 chat UI
    POST /api/chat         text question -> answer, citations, guardrail trace
    POST /api/voice        recorded audio -> transcript, answer, spoken answer
    GET  /api/health       configuration and index status
    GET  /api/policies     what is in the vector database
    GET  /api/tools        tools advertised by the MCP server
    GET  /api/guardrail-events   recent guardrail decisions
"""

from __future__ import annotations

import base64
import logging
import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.agent.graph import HelpdeskAgent
from app.agent.session import SessionStore
from app.config import get_settings
from app.voice.normalise import for_speech, normalise_transcript
from app.voice.stt import STTError, get_transcriber
from app.voice.tts import TTSError, get_speaker

settings = get_settings()
logging.basicConfig(level=settings.log_level, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("helpdesk")

STATIC_DIR = Path(__file__).parent / "static"

agent = HelpdeskAgent(settings)
sessions = SessionStore()
transcriber = get_transcriber(settings)
speaker = get_speaker(settings)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.auto_ingest and agent.store.count() == 0:
        log.info("policy index is empty, building it from %s", settings.policy_dir)
        agent.store.ingest(reset=True)
    log.info("ready: %s model, %s chunks indexed", agent.llm.name, agent.store.count())
    yield


app = FastAPI(
    title="Northwind HR and IT Helpdesk Agent",
    description="RAG over HR/IT policy documents, employee records through an MCP Postgres server, guardrails, and a voice loop.",
    version="1.0.0",
    lifespan=lifespan,
)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str = Field("default", max_length=80)


class ChatResponse(BaseModel):
    answer: str
    blocked: bool = False
    block_reason: str = ""
    route: str = ""
    model: str = ""
    citations: list[dict] = []
    sources: list[dict] = []
    tool_calls: list[dict] = []
    guardrail_events: list[dict] = []
    redactions: dict = {}
    latency_ms: int = 0


class VoiceResponse(ChatResponse):
    transcript: str = ""
    transcript_raw: str = ""
    audio_base64: str = ""
    audio_mime: str = ""


@app.get("/api/health")
async def health() -> dict:
    return {
        "status": "ok",
        "config": settings.public_summary(),
        "documents_indexed": len(agent.store.documents()),
        "chunks_indexed": agent.store.count(),
        "stt": transcriber.name,
        "tts": speaker.name,
    }


@app.get("/api/policies")
async def policies() -> dict:
    documents = agent.store.documents()
    return {"count": len(documents), "documents": documents}


@app.get("/api/tools")
async def tools() -> dict:
    try:
        async with agent.toolbox.session() as session:
            return {"count": len(session.tools), "tools": [
                {"name": tool.name, "description": tool.description, "parameters": tool.input_schema}
                for tool in session.tools
            ]}
    except Exception as exc:  # noqa: BLE001 - surface the reason instead of a 500 page
        raise HTTPException(status_code=503, detail=f"MCP server unavailable: {exc}") from exc


@app.get("/api/guardrail-events")
async def guardrail_events(limit: int = 20) -> dict:
    return {"counts": agent.audit.counts(), "events": agent.audit.recent(limit)}


@app.post("/api/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    history = sessions.history(request.session_id)
    result = await agent.ask(request.message, request.session_id, history)
    sessions.add(request.session_id, request.message, result.answer)
    return ChatResponse(**result.as_dict())


@app.post("/api/voice", response_model=VoiceResponse)
async def voice(file: UploadFile = File(...), session_id: str = Form("default")) -> VoiceResponse:
    suffix = Path(file.filename or "question.webm").suffix or ".webm"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
        handle.write(await file.read())
        audio_path = handle.name
    try:
        raw_transcript = await transcriber.transcribe(audio_path)
    except STTError as exc:
        raise HTTPException(status_code=502, detail=f"Speech to text failed: {exc}") from exc
    finally:
        os.unlink(audio_path)

    transcript = normalise_transcript(raw_transcript)
    if not transcript:
        raise HTTPException(status_code=422, detail="I didn't catch any speech in that recording.")

    history = sessions.history(session_id)
    result = await agent.ask(transcript, session_id, history)
    sessions.add(session_id, transcript, result.answer)

    audio_base64 = ""
    try:
        audio = await speaker.synthesize(for_speech(result.answer))
        audio_base64 = base64.b64encode(audio).decode("ascii")
    except TTSError as exc:
        log.warning("text to speech failed: %s", exc)

    return VoiceResponse(
        **result.as_dict(),
        transcript=transcript,
        transcript_raw=raw_transcript,
        audio_base64=audio_base64,
        audio_mime=speaker.content_type,
    )


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")
