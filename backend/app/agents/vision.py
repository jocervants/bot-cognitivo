"""6. vision — OCR y análisis de imagen/PDF/video local.

Sin API externa: OCR con tesseract si está instalado, extracción de PDF con
pypdf, y frames de video con ffmpeg. Si falta una dependencia, el agente lo
dice en vez de inventar un resultado.
"""
from __future__ import annotations
import asyncio
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..models import AgentResult
from ..state_proxy import uploads
from .base import BaseAgent


class VisionAgent(BaseAgent):
    name = "vision"
    description = ("Extrae texto y contenido de una imagen, PDF o video subido "
                   "(OCR local, sin servicios externos).")
    timeout = 120

    def __init__(self, ollama=None):
        self.ollama = ollama
        self.tesseract = shutil.which("tesseract")
        self.ffmpeg = shutil.which("ffmpeg")

    def tool_schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": {
                "file_id": {"type": "string"},
                "question": {"type": "string",
                             "description": "qué extraer o responder sobre el archivo"}},
                "required": ["file_id"]}}}

    def label(self, args):
        return f"Analizando {str(args.get('file_id', ''))[:12]}"

    async def run(self, args, user_id) -> AgentResult:
        store = uploads()
        rec = store.get(str(args.get("file_id", ""))) if store else None
        if not rec:
            return AgentResult(ok=False, summary="file_id desconocido")
        path = Path(rec["path"])
        mime = rec["mime"]

        try:
            if mime == "application/pdf":
                return await self._pdf(path)
            if mime.startswith("image/"):
                return await self._image(path)
            if mime.startswith(("video/", "audio/")):
                return await self._video(path)
            return AgentResult(ok=False, summary=f"formato no soportado: {mime}")
        except Exception as e:
            return AgentResult(ok=False, summary="análisis falló",
                               text=f"{type(e).__name__}: {e}")

    async def _pdf(self, path: Path) -> AgentResult:
        def extract():
            from pypdf import PdfReader
            r = PdfReader(str(path))
            return r, "\n".join((p.extract_text() or "") for p in r.pages)
        reader, text = await asyncio.to_thread(extract)
        return AgentResult(summary=f"{len(reader.pages)} páginas",
                           text=self._truncate(text.strip() or "(PDF sin texto extraíble)"))

    async def _image(self, path: Path) -> AgentResult:
        if not self.tesseract:
            return AgentResult(
                ok=False, summary="OCR no disponible",
                text="`tesseract` no está instalado. En Debian: "
                     "`apt-get install -y tesseract-ocr tesseract-ocr-spa`")
        with tempfile.TemporaryDirectory() as td:
            p = await asyncio.create_subprocess_exec(
                self.tesseract, str(path), f"{td}/out", "-l", "spa+eng",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            await asyncio.wait_for(p.communicate(), timeout=60)
            txt = Path(f"{td}/out.txt")
            text = txt.read_text(errors="replace") if txt.exists() else ""
        return AgentResult(summary=f"OCR {len(text)} chars",
                           text=self._truncate(text.strip() or "(sin texto legible)"))

    async def _video(self, path: Path) -> AgentResult:
        if not self.ffmpeg:
            return AgentResult(ok=False, summary="ffmpeg no disponible",
                               text="Instala ffmpeg para procesar video.")
        with tempfile.TemporaryDirectory() as td:
            # 1 frame cada 5 s, máximo 12: suficiente para entender el contenido
            p = await asyncio.create_subprocess_exec(
                self.ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(path),
                "-vf", "fps=1/5,scale=640:-1", "-frames:v", "12", f"{td}/f_%02d.png",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            await asyncio.wait_for(p.communicate(), timeout=90)
            frames = sorted(Path(td).glob("f_*.png"))
            texts = []
            if self.tesseract:
                for fr in frames:
                    o = await asyncio.create_subprocess_exec(
                        self.tesseract, str(fr), "stdout", "-l", "spa+eng",
                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            out, _ = await asyncio.wait_for(o.communicate(), timeout=30)
            texts.append(f"[{fr.name}] " + out.decode(errors="replace").strip())
            return AgentResult(
                summary=f"{len(frames)} frames muestreados",
                text=self._truncate("\n\n".join(t for t in texts if t.strip())
                                    or "(video sin texto visible)"))
