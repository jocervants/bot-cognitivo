"""Configuración central. Todo por variables de entorno, sin secretos en código."""
from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # --- Ollama ---
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "bot-cognitivo"
    embed_model: str = "nomic-embed-text"
    keep_alive: str = "-1"          # el modelo nunca se descarga de VRAM
    num_ctx: int = 32768

    # --- Cola de trabajo ---
    queue_max: int = 500
    queue_workers: int = 4          # debe ser <= OLLAMA_NUM_PARALLEL

    # --- Subagentes ---
    browser_pool_size: int = 4
    max_tool_steps: int = 12
    budget_tokens: int = 60_000
    per_tool_timeout: int = 90

    # --- Uploads ---
    upload_dir: str = "/data/uploads"
    max_file_mb: int = 512
    max_total_mb: int = 2048
    max_archive_files: int = 5000
    max_compression_ratio: int = 100

    # --- Seguridad ---
    # Vacío = cualquier host de lectura permitido. Escríbelo en producción.
    allowed_domains: str = ""
    require_approval_for_writes: bool = True
    approval_timeout_s: int = 300

    # --- Multiusuario ---
    redis_url: str = "redis://localhost:6379/0"
    # Sin cuotas: 0 = ilimitado. concurrency_per_user sigue aplicando
    # porque el cuello de botella real es la VRAM.
    concurrency_per_user: int = 2

    @property
    def domain_allowlist(self) -> set[str]:
        return {d.strip().lower() for d in self.allowed_domains.split(",") if d.strip()}

    class Config:
        env_file = ".env"
        extra = "ignore"


@lru_cache
def get_settings() -> Settings:
    return Settings()
