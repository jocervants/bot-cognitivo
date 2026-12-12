"""10. act — el único agente que MUTA el mundo: formularios, envíos, compras.

Siempre con humano en el loop (WRITE_AGENTS en policy.py). No tiene acceso a
credenciales guardadas: solo usa lo que el usuario escribió en el chat.
"""
from __future__ import annotations

from ..models import AgentResult
from .base import BaseAgent


class ActAgent(BaseAgent):
    name = "act"
    description = ("Realiza una acción que cambia estado en el mundo real: enviar "
                   "un formulario, publicar, comentar, comprar, borrar. Requiere "
                   "aprobación explícita del usuario.")
    timeout = 120

    def __init__(self, browser):
        self.browser = browser   # reusa el pool de Playwright de `browse`

    def tool_schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": {
                "url": {"type": "string"},
                "steps": {"type": "array", "description": "secuencia de interacciones",
                          "items": {"type": "object", "properties": {
                              "action": {"type": "string",
                                         "enum": ["fill", "click", "select", "press",
                                                  "wait"]},
                              "selector": {"type": "string"},
                              "value": {"type": "string"}},
                              "required": ["action"]}},
                "expect": {"type": "string",
                           "description": "cómo saber que la acción tuvo éxito"}},
                "required": ["url", "steps"]}}}

    def label(self, args):
        return f"ACTUANDO en {str(args.get('url', ''))[:50]}"

    async def run(self, args, user_id) -> AgentResult:
        steps = args.get("steps") or []
        if not steps:
            return AgentResult(ok=False, summary="sin pasos que ejecutar")
        if not getattr(self.browser, "_ready", False):
            return AgentResult(ok=False, summary="navegador no disponible")

        url = str(args.get("url", ""))
        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        page = await self.browser._pool.get()
        log: list[str] = []
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            for i, st in enumerate(steps[:40], 1):
                action = st.get("action")
                sel = st.get("selector", "")
                val = str(st.get("value", ""))
                try:
                    if action == "fill":
                        await page.fill(sel, val, timeout=10000)
                    elif action == "click":
                        await page.click(sel, timeout=10000)
                        await page.wait_for_load_state("networkidle", timeout=15000)
                    elif action == "select":
                        await page.select_option(sel, val, timeout=10000)
                    elif action == "press":
                        await page.keyboard.press(val or "Enter")
                    elif action == "wait":
                        await page.wait_for_selector(sel, timeout=15000)
                    else:
                        log.append(f"{i}. acción desconocida: {action}")
                        continue
                    log.append(f"{i}. {action} {sel[:40]} ✓")
                except Exception as e:
                    log.append(f"{i}. {action} {sel[:40]} ✗ {type(e).__name__}")
                    return AgentResult(ok=False, summary=f"paso {i} falló",
                                       text="\n".join(log))

            shot = f"/data/uploads/{user_id}/act_{id(page)}.png"
            with open(shot, "wb") as f:
                f.write(await page.screenshot(full_page=False))
            return AgentResult(summary="acción completada",
                               text="\n".join(log) + f"\n\nEvidencia: {shot}",
                               artifacts=[shot])
        except Exception as e:
            return AgentResult(ok=False, summary="acción falló",
                               text="\n".join(log) + f"\n{type(e).__name__}: {e}")
        finally:
            await self.browser._pool.put(page)
