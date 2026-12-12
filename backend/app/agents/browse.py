"""2. browse — pool de Playwright con reutilización de páginas.

Dos decisiones que valen la velocidad:
  - pool de páginas pre-creadas: arranque en frío ~1-2 s vs ~50 ms con pool
  - accessibility tree sobre texto del DOM, no screenshots: órdenes de magnitud
    más barato en tokens y en tiempo
"""
from __future__ import annotations
import asyncio

from ..config import get_settings
from ..models import AgentResult
from .base import BaseAgent

# Extrae solo lo que un humano leería. Un innerHTML completo revienta el contexto.
EXTRACT_JS = """() => {
  const sel = 'h1,h2,h3,h4,p,a,li,td,th,label,code,pre,button';
  const seen = new Set();
  const out = [];
  for (const e of document.querySelectorAll(sel)) {
    const t = (e.innerText || '').trim();
    if (!t || t.length < 2 || seen.has(t)) continue;
    seen.add(t);
    out.push(e.tagName === 'A' && e.href ? `${t} → ${e.href}` : t);
  }
  return out.join('\\n');
}"""


class BrowserAgent(BaseAgent):
    name = "browse"
    description = ("Navega una URL y devuelve el texto extraído del DOM, un "
                   "screenshot, o hace clic en un selector.")
    timeout = 90

    def __init__(self, pool_size: int | None = None):
        self.size = pool_size or get_settings().browser_pool_size
        self._pw = None
        self._browser = None
        self._pool: asyncio.Queue = asyncio.Queue(maxsize=max(1, self.size))
        self._ready = False

    async def start(self):
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            print("[browse] playwright no instalado — `playwright install chromium`")
            return
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(
            headless=True,
            args=["--disable-dev-shm-usage", "--no-sandbox",
                  "--disable-blink-features=AutomationControlled"])
        for _ in range(self.size):
            await self._pool.put(await self._new_page())
        self._ready = True

    async def _new_page(self):
        ctx = await self._browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent=("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"))
        return await ctx.new_page()

    async def stop(self):
        if self._pw:
            await self._pw.stop()

    def tool_schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": {
                "url": {"type": "string"},
                "action": {"type": "string",
                           "enum": ["read", "screenshot", "click", "fill"],
                           "description": "read es el default"},
                "selector": {"type": "string", "description": "para click/fill"},
                "value": {"type": "string", "description": "texto para fill"}},
                "required": ["url"]}}}

    def label(self, args):
        act = args.get("action", "read")
        return f"{act} → {str(args.get('url', ''))[:60]}"

    async def run(self, args, user_id) -> AgentResult:
        if not self._ready:
            return AgentResult(ok=False, summary="navegador no disponible",
                               text="Playwright no está listo. Instala el navegador "
                                    "con `playwright install chromium`.")
        url = str(args.get("url", ""))
        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        page = await self._pool.get()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            action = args.get("action", "read")

            if action == "click":
                await page.click(args["selector"], timeout=10000)
                await page.wait_for_load_state("networkidle", timeout=15000)
            elif action == "fill":
                await page.fill(args["selector"], str(args.get("value", "")),
                                timeout=10000)

            if action == "screenshot":
                png = await page.screenshot(full_page=True, type="png")
                path = f"/data/uploads/{user_id}/shot_{id(page)}.png"
                with open(path, "wb") as f:
                    f.write(png)
                return AgentResult(summary=f"screenshot {len(png)} bytes",
                                   text=f"Captura guardada en {path}",
                                   artifacts=[path])

            text = await page.evaluate(EXTRACT_JS)
            title = await page.title()
            return AgentResult(
                summary=f"{len(text or '')} chars · {title[:50]}",
                text=self._truncate(f"# {title}\nURL: {url}\n\n{text or '(sin texto)'}"))
        except Exception as e:
            return AgentResult(ok=False, summary=f"navegación falló",
                               text=f"No se pudo leer {url}: {type(e).__name__}: {e}")
        finally:
            await self._pool.put(page)
