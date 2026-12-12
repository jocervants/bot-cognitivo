"""8. shell — comandos de build/test/lint en contenedor, sin red.

Nunca en el host. Si no hay Docker, el agente se niega y lo dice: ejecutar
código generado por un LLM en tu máquina anfitriona no es una opción.
"""
from __future__ import annotations
import asyncio
import shutil

from ..models import AgentResult
from .base import BaseAgent

# Prefijos que sí se permiten sin preguntar (solo lectura/análisis).
READONLY = ("ls", "cat", "head", "tail", "wc", "grep", "find", "du", "df", "pwd",
            "file", "stat", "env", "uname", "date", "sort", "uniq", "awk", "sed",
            "git status", "git log", "git diff", "git branch")


class ShellAgent(BaseAgent):
    name = "shell"
    description = ("Ejecuta un comando de shell en un contenedor desechable sin "
                   "acceso a red ni al filesystem del host.")
    timeout = 180

    def __init__(self):
        self.docker = shutil.which("docker")

    def tool_schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": {
                "command": {"type": "string"},
                "reason": {"type": "string", "description": "por qué se necesita"}},
                "required": ["command"]}}}

    def label(self, args):
        return f"$ {str(args.get('command', ''))[:60]}"

    async def run(self, args, user_id) -> AgentResult:
        cmd = str(args.get("command", "")).strip()
        if not cmd:
            return AgentResult(ok=False, summary="comando vacío")

        # Doble candado: encadenamientos y redirecciones siempre a aprobación.
        if any(tok in cmd for tok in ("&&", "||", ";", "`", "$(", ">", "|")) \
                or not cmd.startswith(READONLY):
            pass  # el motor de políticas (WRITE_AGENTS) pide humano igual

        if not self.docker:
            return AgentResult(ok=False, summary="sandbox no disponible",
                               text="Sin Docker no ejecuto shell en el host. "
                                    "Instala Docker o un runner gVisor.")
        full = [self.docker, "run", "--rm", "--network", "none",
                "--memory", "1g", "--cpus", "1", "--pids-limit", "128",
                "--read-only", "--tmpfs", "/tmp:rw,size=512m",
                "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                "alpine:3.20", "/bin/sh", "-c", cmd]
        try:
            p = await asyncio.create_subprocess_exec(
                *full, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, err = await asyncio.wait_for(p.communicate(), timeout=self.timeout - 10)
            text = out.decode(errors="replace")
            if err.strip():
                text += "\n--- stderr ---\n" + err.decode(errors="replace")
            return AgentResult(ok=p.returncode == 0,
                               summary=f"exit {p.returncode}",
                               text=self._truncate(text or "(sin salida)"))
        except asyncio.TimeoutError:
            return AgentResult(ok=False, summary="timeout",
                               text="El comando superó el tiempo límite.")
