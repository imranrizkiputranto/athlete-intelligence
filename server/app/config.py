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
    # Sensor Logger HTTP Push (CTI-14): "left:<key>,right:<key>,hr:<key>", one key per phone
    phone_keys: str = ""
    max_ingest_bytes: int = 10 * 1024 * 1024  # one 1 s batch is about 120 kB with every motion stream
    max_upload_bytes: int = 200 * 1024 * 1024
    max_hr_bytes: int = 200 * 1024 * 1024  # a Sensor Logger export zip is 62 MB or more
    group_window_s: int = 600  # files starting within ±10 min join one run

    # Streamed runs (CTI-18, app/streams.py). A recording has ended when no batch has come for
    # stream_end_after_s (Sensor Logger sends no end marker). stream_sweep_s 0 turns the sweep off.
    stream_end_after_s: int = 120
    stream_sweep_s: int = 30
    stream_min_s: int = 60  # shorter recordings (false starts) are stored but not processed
    stream_lookback_h: int = 48  # recordings older than this are not looked at again
    stream_gap_s: float = 0.5  # a sample gap longer than this (or 3 x the usual interval) counts as a gap
    stream_platform: str = "ios"  # all three phones are iPhones; the Pipeline flips iOS acceleration signs
    stream_timezone: str = "Europe/London"

    pipeline_mode: str = "runpod"  # runpod | fixture (tests)
    # Foot per pod when the file header has none (format v2): pod-data-file.md, pod1 = right, pod2 = left
    pod_feet: str = "pod1:R,pod2:L"
    # Foot phones (since 23 Nov): phone axis pointing to the toes (top edge = +y), see app/roles.py
    foot_phone_forward_axis: str = "+y"

    openrouter_api_key: str = ""
    # openrouter/free routes each request to a randomly chosen free model; the
    # model actually used is stored with every explanation (response "model").
    openrouter_model: str = "openrouter/free"
    openrouter_url: str = "https://openrouter.ai/api/v1/chat/completions"
    llm_timeout_s: float = 90.0
    # Write the run overview (LLM) as soon as a run is processed, so the run page reads a stored one.
    auto_overview: bool = True
    # Follow-up questions from visitors without API_KEY (hosted dashboard), across the whole server.
    public_questions_per_hour: int = 20

    # When set (hosted server), every /api request needs this key in X-Api-Key, until the
    # dashboard login (CTI-19). Empty locally, so the local dashboard works as before.
    api_key: str = ""

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    def pod_key_map(self) -> dict[str, str]:
        pairs = (p.split(":", 1) for p in self.pod_keys.split(",") if ":" in p)
        return {pod.strip(): key.strip() for pod, key in pairs if pod.strip() and key.strip()}

    def phone_key_map(self) -> dict[str, str]:
        pairs = (p.split(":", 1) for p in self.phone_keys.split(",") if ":" in p)
        return {name.strip(): key.strip() for name, key in pairs if name.strip() and key.strip()}

    def pod_foot_map(self) -> dict[str, str]:
        pairs = (p.split(":", 1) for p in self.pod_feet.split(",") if ":" in p)
        return {pod.strip(): foot.strip().upper() for pod, foot in pairs}

    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
