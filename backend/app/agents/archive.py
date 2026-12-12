"""5. archive — descomprimir .zip/.tar con guardas anti zip-bomb.
Siempre pasa por aprobación: un archivo ajeno es el vector de ataque nº1."""
from __future__ import annotations
import asyncio

from .. import state_proxy
from ..models import AgentResult
from .base import BaseAgent


class ArchiveAgent(BaseAgent):
    name = "archive"
    description = ("Descomprime un archivo subido (.zip/.tar/.tgz) en el sandbox y "
                   "devuelve el manifiesto de su contenido. Rechaza zip bombs y "
                   "rutas que escapen del directorio.")
    timeout = 120

    def tool_schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": {
                "file_id": {"type": "string", "description": "id devuelto por /uploads"},
                "list_only": {"type": "boolean",
                              "description": "solo inspeccionar, sin extraer"}},
                "required": ["file_id"]}}}

    def label(self, args):
        return f"Abriendo archivo {str(args.get('file_id', ''))[:12]}"

    async def run(self, args, user_id) -> AgentResult:
        fid = str(args.get("file_id", ""))
        store = state_proxy.uploads()
        if store is None:
            return AgentResult(ok=False, summary="almacén no listo")
        rec = store.get(fid)
        if not rec:
            return AgentResult(ok=False, summary="file_id desconocido",
                               text=f"No hay ningún archivo con id {fid}.")

        try:
            if args.get("list_only"):
                import zipfile
                if zipfile.is_zipfile(rec["path"]):
                    with zipfile.ZipFile(rec["path"]) as z:
                        infos = z.infolist()
                        total = sum(i.file_size for i in infos)
                        lines = [f"{i.filename}  {i.file_size} B" for i in infos[:300]]
                    return AgentResult(
                        summary=f"{len(infos)} miembros · {total} B descomprimido",
                        text="\n".join(lines))
                return AgentResult(ok=False, summary="no es zip")

            entries = await asyncio.to_thread(store.extract_archive, fid)
            total = sum(e["size"] for e in entries)
            lines = [f"{e['name']}  {e['size']} B" for e in entries[:300]]
            return AgentResult(
                summary=f"{len(entries)} archivos · {total} B",
                text="Extraído en el sandbox:\n" + "\n".join(lines),
                meta={"entries": entries})
        except ValueError as e:
            return AgentResult(ok=False, summary="archivo rechazado", text=str(e))
        except Exception as e:
            return AgentResult(ok=False, summary="error al descomprimir",
                               text=f"{type(e).__name__}: {e}")
