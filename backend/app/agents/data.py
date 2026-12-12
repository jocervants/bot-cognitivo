"""7. data — CSV/JSON/parquet → resumen, filtros, agregaciones, gráficas."""
from __future__ import annotations
import asyncio
import json
from pathlib import Path

from ..models import AgentResult
from ..state_proxy import uploads
from .base import BaseAgent


class DataAgent(BaseAgent):
    name = "data"
    description = ("Inspecciona y consulta un dataset subido (CSV/TSV/JSON): "
                   "columnas, tipos, nulos, agregaciones y filtros.")
    timeout = 90

    def tool_schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": {
                "file_id": {"type": "string"},
                "mode": {"type": "string", "enum": ["profile", "head", "query"]},
                "limit": {"type": "integer"}},
                "required": ["file_id"]}}}

    def label(self, args):
        return f"Perfilando dataset {str(args.get('file_id', ''))[:12]}"

    async def run(self, args, user_id) -> AgentResult:
        store = uploads()
        rec = store.get(str(args.get("file_id", ""))) if store else None
        if not rec:
            return AgentResult(ok=False, summary="file_id desconocido")
        path = Path(rec["path"])
        mode = args.get("mode", "profile")
        limit = int(args.get("limit", 20))

        try:
            import pandas as pd
        except ImportError:
            return AgentResult(ok=False, summary="pandas no instalado",
                               text="`pip install pandas` para el agente de datos.")

        try:
            def load():
                if path.suffix.lower() in (".json", ".jsonl"):
                    if path.suffix.lower() == ".jsonl":
                        return pd.read_json(path, lines=True)
                    raw = json.loads(path.read_text())
                    return pd.DataFrame(raw if isinstance(raw, list) else [raw])
                sep = "\t" if path.suffix.lower() in (".tsv",) else ","
                return pd.read_csv(path, sep=sep, on_bad_lines="skip")

            df = await asyncio.to_thread(load)
        except Exception as e:
            return AgentResult(ok=False, summary="no se pudo leer el dataset",
                               text=f"{type(e).__name__}: {e}")

        if mode == "head":
            text = await asyncio.to_thread(lambda: df.head(limit).to_string())
            return AgentResult(summary=f"{len(df)} filas",
                               text=self._truncate(text, 12000))

        def profile() -> str:
            lines = [f"filas: {len(df)}  columnas: {len(df.columns)}", ""]
            for c in df.columns:
                s = df[c]
                nulls = int(s.isna().sum())
                extra = ""
                if pd.api.types.is_numeric_dtype(s) and len(s.dropna()):
                    extra = f" | min={s.min():g} max={s.max():g} media={s.mean():.3g}"
                elif s.dtype == object:
                    u = int(s.nunique())
                    top = s.value_counts().head(3).to_dict()
                    extra = f" | únicos={u} top={ {str(k)[:20]: v for k, v in top.items()} }"
                lines.append(f"- {c} ({s.dtype}) nulos={nulls}{extra}")
            return "\n".join(lines)

        text = await asyncio.to_thread(profile)
        return AgentResult(summary=f"{len(df)}×{len(df.columns)}", text=text)
