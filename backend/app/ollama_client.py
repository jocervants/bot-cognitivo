"""Cliente async para Ollama local.

Ollama responde NDJSON (un JSON por línea), no SSE: hay que parsear línea a
línea y re-emitir como SSE para el navegador.
"""
from __future__ import annotations
import asyncio
import json
from typing import Any, AsyncIterator

import httpx

from .config import get_settings


class OllamaError(RuntimeError):
    pass


class OllamaClient:
    def __init__(self):
        s = get_settings()
        self.s = s
        self.http = httpx.AsyncClient(
            base_url=s.ollama_url,
            # Un 8B en CPU con 32k de contexto puede tardar minutos: timeout alto.
            timeout=httpx.Timeout(900.0, connect=10.0),
            limits=httpx.Limits(max_connections=64, max_keepalive_connections=16),
        )

    async def stream_chat(self, messages: list[dict], tools: list[dict] | None = None,
                          model: str | None = None,
                          keep_alive: str | None = None) -> AsyncIterator[dict]:
        body: dict[str, Any] = {
            "model": model or self.s.ollama_model,
            "messages": messages,
            "stream": True,
            "keep_alive": keep_alive or self.s.keep_alive,
            "options": {"num_ctx": self.s.num_ctx, "temperature": 0.7},
        }
        if tools:
            body["tools"] = tools

        async with self.http.stream("POST", "/api/chat", json=body) as r:
            if r.status_code != 200:
                detail = (await r.aread()).decode(errors="replace")[:400]
                raise OllamaError(f"Ollama {r.status_code}: {detail}")
            async for raw in r.aiter_lines():
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    chunk = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if chunk.get("error"):
                    raise OllamaError(chunk["error"])
                yield chunk
                if chunk.get("done"):
                    return

    async def embed(self, text: str) -> list[float]:
        r = await self.http.post("/api/embed",
                                 json={"model": self.s.embed_model, "input": text})
        r.raise_for_status()
        return r.json()["embeddings"][0]

    async def list_models(self) -> list[str]:
        r = await self.http.get("/api/tags")
        return [m["name"] for m in r.json().get("models", [])]

    async def loaded(self) -> list[dict]:
        r = await self.http.get("/api/ps")
        return r.json().get("models", [])

    async def is_alive(self) -> bool:
        try:
            return (await self.http.get("/api/version")).status_code == 200
        except httpx.HTTPError:
            return False

    async def warmup(self) -> bool:
        """Precarga el modelo al arrancar FastAPI: el primer usuario no espera
        los ~10-30 s de cargar pesos a VRAM."""
        try:
            async for _ in self.stream_chat(
                [{"role": "user", "content": "ok"}], keep_alive="-1"):
                pass
            return True
        except (OllamaError, httpx.HTTPError):
            return False

    async def aclose(self) -> None:
        await self.http.aclose()
