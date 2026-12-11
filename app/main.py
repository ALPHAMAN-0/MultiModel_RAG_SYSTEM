"""FastAPI app.

    uvicorn app.main:app --reload

POST /ask          {"question": "..."} -> {"answer": "...", "sources": [...]}   (the required format)
POST /ask/stream   same request, answered as server-sent events (used by the web page)
POST /chat         /ask plus evidence (tables, figures), working, timing and cost
GET  /history/{id} chat history of a session;  DELETE clears it
GET  /health       is the index loaded, is an LLM configured
GET  /metrics      requests, latency, tokens and estimated cost
GET  /             the web page
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.config import ROOT, settings
from app.history import ChatHistory
from app.indexing import load_or_build
from app.llm import LLMError, make_llm
from app.metrics import Metrics
from app.parser import PDFReadError
from app.pipeline import RAGPipeline
from app.schemas import AskRequest, AskResponse, ChatResponse, Health
from app.streaming import chat_payload, stream_answer

log = logging.getLogger("app")
STATIC_DIR = ROOT / "static"
SessionId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


def _startup() -> tuple[RAGPipeline | None, str | None]:
    """Load (or build) the index and the LLM client. Problems are reported, not fatal:
    the server still starts and /health says what is wrong."""
    try:
        store = load_or_build(settings)
    except PDFReadError as exc:
        return None, f"cannot read the book: {exc}"
    except Exception as exc:  # a broken index file, a model download failure, ...
        log.exception("index could not be loaded")
        return None, f"index could not be loaded: {exc.__class__.__name__}: {exc}"
    problem = None
    try:
        llm = make_llm(settings)
    except LLMError as exc:
        llm, problem = None, str(exc)
    try:
        history = ChatHistory(settings.history_db)
    except Exception as exc:  # read-only disk, bad path: answer anyway, just without history
        log.warning("chat history disabled: %s", exc)
        history = None
    return RAGPipeline(store, llm, settings, history, Metrics()), problem


def get_pipeline(request: Request) -> RAGPipeline:
    p = request.app.state.pipeline
    if p is None:
        raise HTTPException(503, f"The chatbot is not ready: {request.app.state.problem or 'starting up'}")
    return p


# module level, so FastAPI can resolve the (string) annotation
PipelineDep = Annotated[RAGPipeline, Depends(get_pipeline)]


def create_app(pipeline: RAGPipeline | None = None, *, load_on_startup: bool = True) -> FastAPI:
    """Pass a pipeline (or load_on_startup=False) to skip loading the real index; tests do this."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if pipeline is None and load_on_startup:
            app.state.pipeline, app.state.problem = await asyncio.to_thread(_startup)
            if app.state.problem:
                log.warning("started in degraded mode: %s", app.state.problem)
        yield

    app = FastAPI(
        title="Machine Learning Essentials - PDF chatbot",
        version="1.0.0",
        description="Answers questions using only the book Machine_Learning_Essentials.pdf.",
        lifespan=lifespan,
    )
    app.state.pipeline = pipeline
    app.state.problem = None

    @app.exception_handler(LLMError)
    async def llm_error(_: Request, exc: LLMError):
        return JSONResponse(status_code=503, content={"detail": f"The language model is unavailable: {exc}"})

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        log.exception("unhandled error on %s", request.url.path)
        if request.app.state.pipeline is not None:
            request.app.state.pipeline.metrics.record_error()
        return JSONResponse(status_code=500, content={"detail": "Internal error. Please try again."})

    @app.exception_handler(RequestValidationError)
    async def bad_request(_: Request, exc: RequestValidationError):
        errors = exc.errors()
        first = errors[0] if errors else {}
        where = ".".join(str(p) for p in first.get("loc", []) if p != "body")
        message = str(first.get("msg", "invalid request")).removeprefix("Value error, ")
        detail = message if not where or message.startswith(where) else f"{where}: {message}"
        return JSONResponse(status_code=422, content={"detail": detail, "errors": jsonable(errors)})

    # Plain `def` endpoints: embedding and the LLM call are blocking, so FastAPI runs
    # them in its thread pool instead of blocking the event loop.

    @app.post("/ask", response_model=AskResponse, summary="Ask a question (required format)")
    def ask(req: AskRequest, pipeline: PipelineDep) -> AskResponse:
        return AskResponse(**pipeline.ask(req.question, req.session_id).api_dict())

    @app.post("/chat", response_model=ChatResponse, summary="Ask, with evidence, working, timing and cost")
    def chat(req: AskRequest, pipeline: PipelineDep) -> ChatResponse:
        result = pipeline.ask(req.question, req.session_id)
        return ChatResponse(**chat_payload(result, req.session_id))

    @app.post("/ask/stream", summary="Ask, answered as server-sent events")
    def ask_stream(req: AskRequest, pipeline: PipelineDep) -> StreamingResponse:
        return StreamingResponse(
            stream_answer(pipeline, req.question, req.session_id),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/history/{session_id}")
    def get_history(session_id: SessionId, pipeline: PipelineDep) -> dict:
        return {"session_id": session_id, "turns": pipeline.history.get(session_id) if pipeline.history else []}

    @app.delete("/history/{session_id}")
    def clear_history(session_id: SessionId, pipeline: PipelineDep) -> dict:
        removed = pipeline.history.clear(session_id) if pipeline.history else 0
        return {"session_id": session_id, "removed": removed}

    @app.get("/health", response_model=Health)
    def health(request: Request) -> Health:
        p: RAGPipeline | None = request.app.state.pipeline
        problem = request.app.state.problem
        return Health(
            status="ok" if p is not None and p.llm is not None and not problem else "degraded",
            problem=problem,
            chunks=len(p.store.chunks) if p else 0,
            llm=p.llm.name if p and p.llm else "",
            vision=getattr(p.llm, "vision_name", "") if p and p.llm and p.settings.vision else "",
            index=p.store.meta if p else {},
        )

    @app.get("/metrics")
    def metrics(pipeline: PipelineDep) -> dict:
        return pipeline.metrics.snapshot()

    @app.get("/", include_in_schema=False)
    def home() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    settings.figures_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/figures", StaticFiles(directory=settings.figures_dir), name="figures")
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


def jsonable(errors: list[dict]) -> list[dict]:
    """Validation errors can hold exception objects; keep only JSON-friendly fields."""
    return [{"loc": list(e.get("loc", [])), "msg": str(e.get("msg", "")), "type": e.get("type", "")} for e in errors]


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
app = create_app()
