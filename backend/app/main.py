"""FastAPI: SSE streaming, cola de trabajo, subidas, aprobaciones humanas."""
from __future__ import annotations
import asyncio
import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sse_starlette.sse import EventSourceResponse

from .agents import build_agents
from .config import get_settings
from .models import ChatRequest, ToolEvent
from .ollama_client import OllamaClient
from .orchestrator import Orchestrator
from .policy import PolicyEngine
from .queue import QueueFull, WorkQueue
from .uploads import UploadStore

state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    ollama = OllamaClient()
    policy = PolicyEngine()
    agents = build_agents(ollama)

    orch = Orchestrator(ollama, agents, policy)
    q = WorkQueue()

    async def handler(job: dict):
        return job  # el stream vive en /chat/stream; la cola ordena el acceso

    q.bind(handler)
    await q.start()

    for a in agents.values():
        if hasattr(a, "start"):
            try:
                await a.start()
            except Exception as e:
                print(f"[warn] agente {a.name} no arrancó: {e}")

    # Precarga el modelo: el primer usuario no espera a mover pesos a VRAM.
    warm = await ollama.warmup()
    print(f"[ollama] modelo {'cargado' if warm else 'NO disponible — revisa `ollama ps`}'}")

    state.update(ollama=ollama, agents=agents, orch=orch, policy=policy,
                 queue=q, uploads=UploadStore())
    try:
        yield
    finally:
        await q.stop()
        for a in agents.values():
            if hasattr(a, "stop"):
                await a.stop()
        await ollama.aclose()


app = FastAPI(title="Bot Cognitivo", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000"],
                   allow_methods=["*"], allow_headers=["*"], allow_credentials=True)


def user_of(request: Request) -> str:
    """Multiusuario sin cuotas: identificación por header por ahora.
    Sustituye por tu sesión/JWT cuando añadas auth."""
    return request.headers.get("x-user-id", "anonymous")[:64] or "anonymous"


# ---------------- SSE ----------------
@app.post("/chat/stream")
async def chat_stream(req: ChatRequest, request: Request):
    user = user_of(request)
    q: WorkQueue = state["queue"]
    orch: Orchestrator = state["orch"]

    # Turno en la cola antes de tocar el modelo.
    try:
        await q.submit(req.session_id, user, {"messages": req.messages}, priority=0)
    except QueueFull as e:
        return JSONResponse({"error": str(e)}, status_code=429)

    pos = q.position(req.session_id)
    messages = [{"role": m.role, "content": m.content} for m in req.messages]

    async def event_stream():
        try:
            if pos > 0:
                yield {"event": "queue", "data": json.dumps(
                    {"position": pos, "message": f"en cola: {pos} por delante"})}

            await q.wait(req.session_id, timeout=120)   # turno

            async for ev in orch.run(messages, user, model=req.model):
                e: ToolEvent = ev
                yield {"event": e.type,
                       "data": json.dumps(e.model_dump(exclude_none=True),
                                          ensure_ascii=False)}
                if e.type != "token":
                    yield {"comment": "keep-alive"}   # proxies cortan streams mudos
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            yield {"event": "error", "data": json.dumps(
                {"code": "internal", "message": str(exc)[:300]})}
        finally:
            q.resolve(req.session_id, result={"ok": True})

    return EventSourceResponse(event_stream(), headers={
        "Cache-Control": "no-cache, no-transform",
        "X-Accel-Buffering": "no",     # desactiva buffering de nginx
        "Connection": "keep-alive",
    })


# ---------------- aprobaciones humanas ----------------
@app.post("/approvals/{approval_id}")
async def resolve_approval(approval_id: str, grant: bool = True):
    ok: bool = state["policy"].resolve(approval_id, grant)
    if not ok:
        raise HTTPException(404, "aprobación expirada o inexistente")
    return {"ok": True, "granted": grant}


# ---------------- subidas ----------------
@app.post("/uploads")
async def upload_files(request: Request, files: list[UploadFile] = File(...)):
    user = user_of(request)
    store: UploadStore = state["uploads"]
    s = get_settings()
    out = []
    for f in files:
        data = await f.read()
        try:
            rec = await store.save(user, f.filename or "file", data)
            out.append({k: rec[k] for k in ("id", "name", "size", "mime", "sha256")})
        except ValueError as e:
            out.append({"name": f.filename, "error": str(e)})
    return {"files": out, "max_file_mb": s.max_file_mb}


@app.post("/uploads/{file_id}/extract")
async def extract(file_id: str):
    """Descomprimir .zip/.tar en sandbox, con guardas anti zip-bomb."""
    try:
        entries = state["uploads"].extract_archive(file_id)
        return {"ok": True, "count": len(entries),
                "entries": [{"name": e["name"], "size": e["size"]} for e in entries[:500]]}
    except KeyError:
        raise HTTPException(404, "archivo no encontrado")
    except ValueError as e:
        raise HTTPException(422, str(e))


# ---------------- observabilidad ----------------
@app.get("/health")
async def health():
    ollama: OllamaClient = state["ollama"]
    return {
        "ok": await ollama.is_alive(),
        "ollama": await ollama.is_alive(),
        "loaded_models": await ollama.loaded(),
        "agents": list(state["agents"].keys()),
        "queue": state["queue"].snapshot(),
    }


@app.get("/models")
async def models():
    return {"models": await state["ollama"].list_models()}
