"""4. fs — leer y transformar archivos del workspace.
Acotado AL directorio del usuario: no puede salir de él ni ver el de otros."""
from __future__ import annotations
from pathlib import Path

from ..config import get_settings
from ..models import AgentResult
from .base import BaseAgent


class FsAgent(BaseAgent):
    name = "fs"
    description = ("Lista, lee o escribe archivos dentro del workspace del "
                   "usuario. No puede salir de ese directorio.")
    timeout = 30

    def __init__(self):
        self.root = Path(get_settings().upload_dir).resolve()

    def tool_schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": {
                "action": {"type": "string", "enum": ["list", "read", "write", "find"]},
                "path": {"type": "string", "description": "ruta relativa al workspace"},
                "content": {"type": "string", "description": "para write"},
                "pattern": {"type": "string", "description": "glob para find"}},
                "required": ["action"]}}}

    def label(self, args):
        return f"fs {args.get('action')} {str(args.get('path', ''))[:40]}"

    def _resolve(self, user_id: str, rel: str) -> Path:
        base = (self.root / user_id).resolve()
        target = (base / (rel or "")).resolve()
        if not str(target).startswith(str(base)):
            raise ValueError("ruta fuera del workspace")
        return target

    async def run(self, args, user_id) -> AgentResult:
        action = args.get("action")
        try:
            target = self._resolve(user_id, str(args.get("path", "")))
        except ValueError as e:
            return AgentResult(ok=False, summary="ruta rechazada", text=str(e))

        try:
            if action == "list":
                if not target.is_dir():
                    return AgentResult(ok=False, summary="no es directorio")
                rows = []
                for p in sorted(target.rglob("*"))[:500]:
                    if p.is_file():
                        rows.append(f"{p.relative_to(target)}  {p.stat().st_size} B")
                return AgentResult(summary=f"{len(rows)} archivos",
                                   text="\n".join(rows) or "(vacío)")

            if action == "read":
                if not target.is_file():
                    return AgentResult(ok=False, summary="archivo no existe")
                size = target.stat().st_size
                if size > 5 * 1024 * 1024:
                    return AgentResult(ok=False, summary="archivo muy grande",
                                       text=f"{size} bytes: usa `code` para procesarlo")
                return AgentResult(summary=f"{size} B",
                                   text=self._truncate(
                                       target.read_text(errors="replace"), 20000))

            if action == "find":
                pat = args.get("pattern") or "*"
                hits = [str(p.relative_to(target)) for p in target.rglob(pat)
                        if p.is_file()][:200]
                return AgentResult(summary=f"{len(hits)} coincidencias",
                                   text="\n".join(hits) or "(nada)")

            if action == "write":
                target.parent.mkdir(parents=True, exist_ok=True)
                data = str(args.get("content", ""))
                target.write_text(data, encoding="utf-8")
                return AgentResult(summary=f"escrito {len(data)} chars",
                                   text=f"OK: {target.relative_to(self.root)}")

            return AgentResult(ok=False, summary=f"acción inválida: {action}")
        except Exception as e:
            return AgentResult(ok=False, summary="error de fs",
                               text=f"{type(e).__name__}: {e}")
