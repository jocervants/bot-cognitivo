"""Cola de trabajo con prioridad, backpressure y estado por usuario.

Por qué existe: Ollama solo atiende OLLAMA_NUM_PARALLEL requests a la vez
(1 por defecto). Sin cola, 8 usuarios concurrentes = 7 peticiones colgadas
hasta el timeout. Con cola, hay orden, métricas de espera y 429 honesto.
"""
from __future__ import annotations
import asyncio
import itertools
import time
from typing import Any, Awaitable, Callable

from .config import get_settings


class QueueFull(RuntimeError):
    pass


class WorkQueue:
    def __init__(self):
        self.s = get_settings()
        self._q: asyncio.PriorityQueue = asyncio.PriorityQueue(maxsize=self.s.queue_max)
        self._seq = itertools.count()
        self._inflight: dict[str, dict] = {}
        self._per_user: dict[str, int] = {}
        self._handler: Callable[[dict], Awaitable[Any]] | None = None
        self._workers: list[asyncio.Task] = []
        self.stats = {"served": 0, "rejected": 0, "failed": 0,
                      "wait_ms_total": 0.0, "inflight": 0}

    def bind(self, handler: Callable[[dict], Awaitable[Any]]) -> None:
        self._handler = handler

    async def submit(self, job_id: str, user_id: str, payload: dict,
                     priority: int = 0) -> None:
        """priority: 0=interactivo (SSE), 1=agente, 2=batch."""
        limit = self.s.concurrency_per_user
        if limit and self._per_user.get(user_id, 0) >= limit:
            self.stats["rejected"] += 1
            raise QueueFull(f"usuario con {limit} tareas en vuelo (sin cuotas, "
                            f"pero la VRAM sí tiene techo)")
        try:
            self._q.put_nowait((priority, next(self._seq), job_id))
        except asyncio.QueueFull:
            self.stats["rejected"] += 1
            raise QueueFull("servidor saturado, reintenta en unos segundos")

        self._inflight[job_id] = {"user": user_id, "priority": priority,
                                  "enqueued_at": time.time(), "done": asyncio.Event(),
                                  "result": None}
        self._per_user[user_id] = self._per_user.get(user_id, 0) + 1
        self.stats["inflight"] = len(self._inflight)

    def position(self, job_id: str) -> int:
        """Puesto aproximado en cola, para el evento SSE `queue`."""
        mine = self._inflight.get(job_id, {}).get("priority", 0)
        ahead = sum(1 for j in self._inflight.values()
                    if j["priority"] < mine or (j["priority"] == mine
                                                and j["enqueued_at"]
                                                < self._inflight[job_id]["enqueued_at"]))
        return ahead

    def resolve(self, job_id: str, result: Any = None, error: str | None = None) -> None:
        j = self._inflight.get(job_id)
        if not j:
            return
        j["result"] = {"result": result, "error": error}
        j["done"].set()

    async def wait(self, job_id: str, timeout: float = 900) -> dict:
        j = self._inflight.get(job_id)
        if not j:
            raise KeyError(job_id)
        await asyncio.wait_for(j["done"].wait(), timeout)
        return j["result"] or {}

    async def _worker(self, idx: int) -> None:
        assert self._handler is not None
        while True:
            priority, _, job_id = await self._q.get()
            j = self._inflight.get(job_id)
            if not j:
                self._q.task_done()
                continue
            self.stats["wait_ms_total"] += (time.time() - j["enqueued_at"]) * 1000
            try:
                self.resolve(job_id, result=await self._handler(j))
                self.stats["served"] += 1
            except Exception as e:            # un job roto nunca mata el worker
                self.resolve(job_id, error=f"{type(e).__name__}: {e}")
                self.stats["failed"] += 1
            finally:
                uid = j["user"]
                self._per_user[uid] = max(0, self._per_user.get(uid, 1) - 1)
                self._inflight.pop(job_id, None)
                self.stats["inflight"] = len(self._inflight)
                self._q.task_done()

    async def start(self) -> None:
        n = self.s.queue_workers
        for i in range(n):
            self._workers.append(asyncio.create_task(self._worker(i), name=f"wq-{i}"))

    async def stop(self) -> None:
        for t in self._workers:
            t.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()

    def snapshot(self) -> dict:
        avg = (self.stats["wait_ms_total"] / self.stats["served"]
               if self.stats["served"] else 0.0)
        return {**self.stats, "avg_wait_ms": round(avg, 1),
                "queued": self._q.qsize(), "workers": self.s.queue_workers,
                "per_user_limit": self.s.concurrency_per_user}
