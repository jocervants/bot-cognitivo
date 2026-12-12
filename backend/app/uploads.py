"""Subida y descompresión segura.

Aceptamos formatos amplios, pero nada se ejecuta ni se descomprime fuera del
sandbox. Tres ataques reales que esto cierra: path traversal (../../etc/passwd),
zip bomb (42.zip → 4,5 PB) y ratio de compresión anómalo.
"""
from __future__ import annotations
import hashlib
import io
import shutil
import tarfile
import uuid
import zipfile
from pathlib import Path

from . import audit
from .config import get_settings

# Sniffing por magic bytes, no por Content-Type (lo controla el atacante).
MAGIC = {
    b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg",
    b"GIF8": "image/gif", b"%PDF": "application/pdf",
    b"PK\x03\x04": "application/zip", b"\x1f\x8b": "application/gzip",
    b"Rar!": "application/x-rar", b"7z\xbc\xaf": "application/x-7z-compressed",
    b"OggS": "audio/ogg", b"\x1aE\xdf\xa3": "video/webm",
}


def sniff(head: bytes) -> str:
    for magic, mime in MAGIC.items():
        if head.startswith(magic):
            return mime
    try:
        head.decode("utf-8")
        return "text/plain"
    except UnicodeDecodeError:
        return "application/octet-stream"


class UploadStore:
    def __init__(self):
        self.s = get_settings()
        self.root = Path(self.s.upload_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self._index: dict[str, dict] = {}

    def path_for(self, user_id: str, file_id: str) -> Path:
        return self.root / user_id / file_id

    async def save(self, user_id: str, name: str, data: bytes) -> dict:
        s = self.s
        if len(data) > s.max_file_mb * 1024 * 1024:
            raise ValueError(f"archivo excede {s.max_file_mb} MB")

        mime = sniff(data[:8192])
        file_id = uuid.uuid4().hex
        dest = self.path_for(user_id, file_id)
        dest.parent.mkdir(parents=True, exist_ok=True)

        # Nombre original sanitizado: se guarda como metadato, nunca como ruta.
        safe_name = Path(name).name.replace("..", "_")[:180] or "file"
        dest.write_bytes(data)

        rec = {"id": file_id, "name": safe_name, "size": len(data), "mime": mime,
               "sha256": hashlib.sha256(data).hexdigest(),
               "path": str(dest), "user": user_id}
        self._index[file_id] = rec
        audit.upload(user_id, safe_name, len(data), mime, "stored")
        return rec

    def get(self, file_id: str) -> dict | None:
        return self._index.get(file_id)

    # ---------- descompresión ----------
    def extract_archive(self, file_id: str) -> list[dict]:
        s = self.s
        rec = self._index.get(file_id)
        if not rec:
            raise KeyError(file_id)
        src = Path(rec["path"])
        out_dir = src.parent / f"{file_id}_x"
        out_dir.mkdir(parents=True, exist_ok=True)

        if zipfile.is_zipfile(src):
            entries = self._unzip(src, out_dir, s)
        elif tarfile.is_tarfile(src):
            entries = self._untar(src, out_dir, s)
        else:
            raise ValueError("no es un archivo soportado (.zip/.tar/.tgz)")

        audit.upload(rec["user"], rec["name"], rec["size"], rec["mime"],
                     f"extracted:{len(entries)}")
        return entries

    def _guard_path(self, base: Path, member: str) -> Path:
        """Bloquea path traversal y enlaces que escapen del directorio."""
        target = (base / member).resolve()
        if not str(target).startswith(str(base.resolve())):
            raise ValueError(f"ruta insegura en archivo: {member}")
        return target

    def _unzip(self, src: Path, out_dir: Path, s) -> list[dict]:
        out: list[dict] = []
        total = 0
        with zipfile.ZipFile(src) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if len(infos) > s.max_archive_files:
                raise ValueError(f"archivo con demasiados miembros ({len(infos)})")
            for info in infos:
                total += info.file_size
                if total > s.max_total_mb * 1024 * 1024:
                    raise ValueError("zip bomb: supera el límite descomprimido")
                if (info.compress_size and info.file_size
                        and info.file_size / info.compress_size > s.max_compression_ratio):
                    raise ValueError(f"ratio de compresión anómalo: {info.filename}")
                target = self._guard_path(out_dir, info.filename)
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as fsrc, open(target, "wb") as fdst:
                    while chunk := fsrc.read(1 << 20):      # streaming, no read()
                        fdst.write(chunk)
                out.append({"name": info.filename, "size": info.file_size,
                            "path": str(target)})
        return out

    def _untar(self, src: Path, out_dir: Path, s) -> list[dict]:
        out: list[dict] = []
        total = 0
        with tarfile.open(src) as t:
            for m in t.getmembers():
                if not m.isfile():
                    continue
                if m.issym() or m.islnk():
                    raise ValueError(f"enlace sospechoso: {m.name}")
                total += m.size
                if total > s.max_total_mb * 1024 * 1024:
                    raise ValueError("archive bomb: supera el límite descomprimido")
                target = self._guard_path(out_dir, m.name)
                target.parent.mkdir(parents=True, exist_ok=True)
                fsrc = t.extractfile(m)
                if fsrc is None:
                    continue
                with open(target, "wb") as fdst:
                    shutil.copyfileobj(fsrc, fdst, length=1 << 20)
                out.append({"name": m.name, "size": m.size, "path": str(target)})
        return out
