"""Settings from environment variables (or server/.env). Secrets never live in code."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

SERVER_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVER_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=SERVER_DIR / ".env", extra="ignore")

    mongo_url: str = "mongodb://127.0.0.1:27017"
    mongo_db: str = "runpod"
    data_dir: Path = REPO_ROOT / "data"

    # "pod1:key1,pod2:key2" (upload.md section 3)
    pod_keys: str = ""
    max_upload_bytes: int = 200 * 1024 * 1024
    max_hr_bytes: int = 50 * 1024 * 1024
    group_window_s: int = 600  # files starting within ±10 min join one run

    pipeline_mode: str = "fixture"  # fixture | runpod

    openrouter_api_key: str = ""
    # openrouter/free routes each request to a randomly chosen free model; the
    # model actually used is stored with every explanation (response "model").
    openrouter_model: str = "openrouter/free"
    openrouter_url: str = "https://openrouter.ai/api/v1/chat/completions"
    llm_timeout_s: float = 90.0

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    def pod_key_map(self) -> dict[str, str]:
        pairs = (p.split(":", 1) for p in self.pod_keys.split(",") if ":" in p)
        return {pod.strip(): key.strip() for pod, key in pairs if pod.strip() and key.strip()}

    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
