"""Motor de políticas: allowlist de dominios + gates de aprobación.

Esto no filtra lo que el modelo puede *decir*. Restringe lo que el *sistema*
puede *hacer*: escribir, enviar, autenticar o gastar dinero siempre pasa
por un humano. Es lo que hace desplegable un agente autónomo.
"""
from __future__ import annotations
import asyncio
import uuid
from urllib.parse import urlparse

from .config import get_settings
from .models import Verdict

# Agentes que pueden mutar estado externo o gastar dinero.
WRITE_AGENTS = {"act", "http", "shell", "fs_write", "code"}

# Nunca se navega ni se llama por red, pase lo que pase en el allowlist.
HARD_DENY_HOSTS = {
    "169.254.169.254",        # metadatos de cloud (robo de credenciales IAM)
    "metadata.google.internal",
    "localhost", "127.0.0.1", "0.0.0.0", "::1",   # SSRF al propio host
}


class PolicyEngine:
    def __init__(self):
        self.settings = get_settings()
        self._pending: dict[str, asyncio.Event] = {}
        self._decisions: dict[str, bool] = {}

    # ---------- chequeo principal ----------
    def check(self, agent: str, args: dict, user_id: str) -> Verdict:
        s = self.settings
        url = args.get("url") or args.get("uri") or ""
        domain = urlparse(url).hostname or "" if url else ""
        domain = domain.lower()

        # 1. SSRF / metadatos: bloqueo duro, sin excepción ni aprobación.
        if domain in HARD_DENY_HOSTS or domain.endswith(".internal"):
            return Verdict(allowed=False, action=agent, domain=domain,
                           reason="host bloqueado (SSRF/metadatos)")
        if url and self._is_private_ip(domain):
            return Verdict(allowed=False, action=agent, domain=domain,
                           reason="red privada bloqueada")

        # 2. Allowlist explícita (solo si el usuario la configuró).
        allow = s.domain_allowlist
        if url and allow and domain and not self._in_allowlist(domain, allow):
            return Verdict(allowed=False, action=agent, domain=domain,
                           reason=f"{domain} no está en allowed_domains")

        # 3. Gates de escritura: humano en el loop.
        if agent in WRITE_AGENTS and s.require_approval_for_writes:
            return Verdict(allowed=True, needs_approval=True, action=agent,
                           domain=domain, approval_id=uuid.uuid4().hex,
                           reason=f"{agent} puede mutar estado externo")

        return Verdict(allowed=True, action=agent, domain=domain)

    # ---------- aprobaciones humanas ----------
    async def wait_approval(self, approval_id: str, timeout: int | None = None) -> bool:
        """Bloquea hasta que el usuario apruebe/rechace o venza el timeout.
        Timeout = rechazo. Un agente nunca asume consentimiento por silencio."""
        s = self.settings
        ev = asyncio.Event()
        self._pending[approval_id] = ev
        try:
            await asyncio.wait_for(ev.wait(), timeout or s.approval_timeout_s)
            return self._decisions.get(approval_id, False)
        except asyncio.TimeoutError:
            return False
        finally:
            self._pending.pop(approval_id, None)
            self._decisions.pop(approval_id, None)

    def resolve(self, approval_id: str, granted: bool) -> bool:
        """Lo llama POST /approvals/{id} desde el botón de la UI."""
        if approval_id not in self._pending:
            return False
        self._decisions[approval_id] = granted
        self._pending[approval_id].set()
        return True

    # ---------- helpers ----------
    @staticmethod
    def _in_allowlist(domain: str, allow: set[str]) -> bool:
        return any(domain == d or domain.endswith("." + d) for d in allow)

    @staticmethod
    def _is_private_ip(host: str) -> bool:
        import ipaddress
        try:
            ip = ipaddress.ip_address(host)
            return (ip.is_private or ip.is_loopback or ip.is_link_local
                    or ip.is_reserved or ip.is_multicast)
        except ValueError:
            return False   # es un nombre, no un IP literal
