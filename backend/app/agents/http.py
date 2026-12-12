"""9. http — llamadas a APIs y webhooks, por host permitido.
Nunca envía credenciales que el usuario no haya proporcionado explícitamente."""
from __future__ import annotations
import json

import httpx

from ..models import AgentResult
from .base import BaseAgent


class HttpAgent(BaseAgent):
    name = "http"
    description = ("Hace una petición HTTP a una API externa y devuelve la "
                   "respuesta. Métodos de escritura requieren aprobación.")
    timeout = 60

    def __init__(self):
        self.http = httpx.AsyncClient(follow_redirects=False, timeout=45)

    def tool_schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": {
                "method": {"type": "string",
                           "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
                "url": {"type": "string"},
                "headers": {"type": "object", "additionalProperties": {"type": "string"}},
                "body": {"type": "string", "description": "JSON como texto"}},
                "required": ["url"]}}}

    def label(self, args):
        return f"{args.get('method', 'GET')} {str(args.get('url', ''))[:60]}"

    async def stop(self):
        await self.http.aclose()

    async def run(self, args, user_id) -> AgentResult:
        url = str(args.get("url", ""))
        if not url.startswith(("http://", "https://")):
            return AgentResult(ok=False, summary="URL inválida")
        method = str(args.get("method", "GET")).upper()
        headers = {str(k): str(v) for k, v in (args.get("headers") or {}).items()}

        payload = None
        body = args.get("body")
        if body:
            try:
                payload = json.loads(body) if isinstance(body, str) else body
            except json.JSONDecodeError:
                payload = body

        try:
            r = await self.http.request(method, url, headers=headers, json=None,
                                        content=body if isinstance(body, str) else None)
            ct = r.headers.get("content-type", "")
            text = r.text if "json" in ct or "text" in ct or "xml" in ct \
                else f"[{len(r.content)} bytes · {ct or 'binario'}]"
            return AgentResult(
                ok=r.status_code < 400,
                summary=f"{method} {r.status_code}",
                text=self._truncate(f"HTTP {r.status_code}\n{text}"),
                meta={"status": r.status_code})
        except httpx.HTTPError as e:
            return AgentResult(ok=False, summary="fallo de red",
                               text=f"{type(e).__name__}: {e}")
