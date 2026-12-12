"""3. code — ejecuta código en sandbox sin red.

REGLA DURANTE EL DESARROLLO: usa solo el sandbox del agente `code`. No
compiles ni ejecutes en el host. Un agente que ejecuta en tu máquina pierde
toda la garantía del sandbox.

Sin Docker: contenedor python:3.11-slim con --network none y cgroups limitados.
En producción real, muévelo a gVisor/Firecracker.
"""
from __future__ import annotations
import asyncio
import shutil
import uuid

from ..models import AgentResult
from .base import BaseAgent


class CodeAgent(BaseAgent):
    name = "code"
    description = ("Escribe y ejecuta código Python o bash en un sandbox aislado "
                   "(sin red). Devuelve stdout/stderr.")
    timeout = 120

    def __init__(self):
        self.docker = shutil.which("docker")

    def tool_schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": {
                "language": {"type": "string", "enum": ["python", "bash"]},
                "code": {"type": "string"},
                "files": {"type": "array", "items": {"type": "string"},
                          "description": "file_ids del workspace a incluir"}},
                "required": ["language", "code"]}}}

    def label(self, args):
        return f"Ejecutando {args.get('language', 'python')} en sandbox"

    async def run(self, args, user_id) -> AgentResult:
        lang = args.get("language", "python")
        code = str(args.get("code", ""))
        if not code.strip():
            return AgentResult(ok=False, summary="código vacío")
        if lang not in ("python", "bash"):
            return AgentResult(ok=False, summary=f"lenguaje no soportado: {lang}")

        if not self.docker:
            return AgentResult(
                ok=False, summary="sandbox no disponible",
                text="Docker no está instalado, así que NO ejecuto nada en el host. "
                     "Instala Docker o configura un runner gVisor/Firecracker.")

        wid = uuid.uuid4().hex[:12]
        work = f"/tmp/sbx-{wid}"
        await asyncio.to_thread(shutil.rmtree, work, True)
        await asyncio.to_thread(shutil.makedirs, work, True)

        fname = "main.py" if lang == "python" else "main.sh"
        runner = ["python3", f"/w/{fname}"] if lang == "python" else ["bash", f"/w/{fname}"]
        with open(f"{work}/{fname}", "w") as f:
            f.write(code)

        cmd = [self.docker, "run", "--rm",
               "--network", "none",                 # sin red: nada de exfiltración
               "--memory", "1g", "--cpus", "1", "--pids-limit", "128",
               "--read-only", "--tmpfs", "/tmp:rw,size=256m",
               "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
               "-v", f"{work}:/w:ro", "-w", "/tmp",
               "python:3.11-slim", *runner]
        try:
            p = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, err = await asyncio.wait_for(p.communicate(), timeout=self.timeout - 5)
            stdout = out.decode(errors="replace")
            stderr = err.decode(errors="replace")
            body = self._truncate(stdout, 12000)
            if stderr.strip():
                body += "\n--- stderr ---\n" + self._truncate(stderr, 4000)
            return AgentResult(ok=p.returncode == 0,
                               summary=f"exit {p.returncode} · {len(stdout)} chars",
                               text=body or "(sin salida)",
                               meta={"exit_code": p.returncode})
        except asyncio.TimeoutError:
            return AgentResult(ok=False, summary="timeout de ejecución",
                               text="El código superó el tiempo límite.")
        finally:
            await asyncio.to_thread(shutil.rmtree, work, True)
