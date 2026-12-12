"""1. search — búsqueda web sin API key (DuckDuckGo HTML), dedupe y ranking.
Sin gate: solo lectura."""
from __future__ import annotations
import re
import urllib.parse

import httpx

from ..models import AgentResult
from .base import BaseAgent

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
TAG = re.compile(r"<[^>]+>")
ENT = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#x27;": "'",
       "&#39;": "'", "&nbsp;": " "}


def _clean(html: str) -> str:
    text = TAG.sub(" ", html or "")
    for k, v in ENT.items():
        text = text.replace(k, v)
    return re.sub(r"\s+", " ", text).strip()


class SearchAgent(BaseAgent):
    name = "search"
    description = "Busca en la web y devuelve títulos, URLs y fragmentos."
    timeout = 30

    def __init__(self):
        self.http = httpx.AsyncClient(headers={"User-Agent": UA}, follow_redirects=True)

    def tool_schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": {
                "query": {"type": "string", "description": "consulta de búsqueda"},
                "max_results": {"type": "integer", "minimum": 1, "maximum": 20}},
                "required": ["query"]}}}

    def label(self, args):
        return f"Buscando “{str(args.get('query', ''))[:60]}”"

    async def stop(self):
        await self.http.aclose()

    async def run(self, args, user_id) -> AgentResult:
        query = str(args.get("query", "")).strip()
        if not query:
            return AgentResult(ok=False, summary="query vacía")
        n = max(1, min(int(args.get("max_results", 8) or 8), 20))
        url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode(
            {"q": query, "kl": "wt-wt"})
        try:
            r = await self.http.get(url, timeout=20)
            r.raise_for_status()
        except httpx.HTTPError as e:
            return AgentResult(ok=False, summary=f"búsqueda falló: {e}")

        results, seen = [], set()
        for block in re.findall(r'<div class="result__body"[^>]*>(.*?)</div>\s*</div>',
                                r.text, re.S)[: n * 3]:
            href_m = re.search(r'class="result__a"[^>]*href="([^"]+)"', block)
            title_m = re.search(r'class="result__a"[^>]*>(.*?)</a>', block, re.S)
            snip_m = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', block, re.S)
            if not (href_m and title_m):
                continue
            link = urllib.parse.unquote(href_m.group(1))
            if "//duckduckgo.com/l/?" in link:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
                link = (qs.get("uddg") or [link])[0]
            if link in seen:
                continue
            seen.add(link)
            results.append({"title": _clean(title_m.group(1))[:200], "url": link,
                            "snippet": _clean(snip_m.group(1))[:400] if snip_m else ""})
            if len(results) >= n:
                break

        if not results:
            return AgentResult(ok=False, summary="sin resultados",
                               text=f"La búsqueda de “{query}” no devolvió nada útil.")

        lines = [f"{i}. {r['title']}\n   {r['url']}\n   {r['snippet']}"
                 for i, r in enumerate(results, 1)]
        return AgentResult(summary=f"{len(results)} resultados",
                           text="\n".join(lines), meta={"results": results})
