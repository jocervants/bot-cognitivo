"""Puño débil deliberado: evita imports circulares entre agents/ y main.py.
main.py llama a bind() al arrancar; los agentes leen el store por aquí."""
from __future__ import annotations
from typing import Any, Callable

_uploads: Callable[[], Any] | None = None


def bind(fn: Callable[[], Any]) -> None:
    global _uploads
    _uploads = fn


def uploads():
    return _uploads() if _uploads else None
