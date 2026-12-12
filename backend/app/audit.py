"""Bitácora append-only de todo lo que hizo cada subagente.

Sin esto no puedes depurar un agente autónomo ni defender una decisión.
Escribe JSONL: fácil de tail, fácil de mandar a Loki/CloudWatch después.
"""
from __future__ import annotations
import json
import time
from pathlib import Path
from typing import Any

AUDIT_PATH = Path("/data/uploads/audit.jsonl")


def log_event(**fields: Any) -> None:
    rec = {"ts": time.time(), **fields}
    try:
        AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
        with AUDIT_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
    except OSError:
        # La auditoría nunca debe tumbar una petición en curso.
        pass


def tool_call(agent: str, user_id: str, args: dict, *, decision: str,
              result: str = "", ms: int = 0) -> None:
    """Registra args TRUNCADOS: nunca dejes tokens/contraseñas enteros en el log."""
    safe = {k: (str(v)[:200] + "…[trunc]" if len(str(v)) > 200 else v)
            for k, v in args.items()}
    log_event(kind="tool", agent=agent, user=user_id, args=safe,
              decision=decision, result=result[:500], ms=ms)


def approval(approval_id: str, user_id: str, action: str, domain: str,
             granted: bool) -> None:
    log_event(kind="approval", approval_id=approval_id, user=user_id,
              action=action, domain=domain, granted=granted)


def upload(user_id: str, name: str, size: int, mime: str, verdict: str) -> None:
    log_event(kind="upload", user=user_id, name=name, size=size,
              mime=mime, verdict=verdict)
