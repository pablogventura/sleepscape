"""Process settings. Environment variables use the SLEEPSCAPE_ prefix."""

import json
import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SLEEPSCAPE_", extra="ignore")

    data_dir: Path = Path("data")
    admin_host: str = "0.0.0.0"
    admin_port: int = 8099
    stream_host: str = "0.0.0.0"
    stream_port: int = 8098
    announced_base_url: str = ""
    admin_token: str = ""
    dev_open_auth: bool = True
    ingress_allow_ip: str = ""
    ha_url: str = ""
    ha_token: str = ""
    use_simulator: bool = True
    fade_in_seconds: float = 4.0
    fade_out_seconds: float = 4.0
    max_sessions: int = 4
    max_active_sources: int = 16
    max_upload_bytes: int = 200_000_000
    static_dir: Path = Path("sleepscape_app/frontend/dist")
    resume_on_start: bool | None = None
    max_device_volume: float | None = None


def load_settings() -> Settings:
    apply_supervisor_options()
    return Settings()


def apply_supervisor_options(options_path: Path = Path("/data/options.json")) -> None:
    """Map a Home Assistant add-on options file onto unset environment variables."""
    if options_path.is_file():
        data = json.loads(options_path.read_text(encoding="utf-8"))
        host = str(data.get("announced_host") or "").strip()
        if host:
            _set_default("SLEEPSCAPE_ANNOUNCED_BASE_URL", f"http://{host}:8098")
        token = str(data.get("api_token") or "")
        if token:
            _set_default("SLEEPSCAPE_ADMIN_TOKEN", token)
            _set_default("SLEEPSCAPE_DEV_OPEN_AUTH", "0")
        if "resume_on_start" in data:
            _set_default("SLEEPSCAPE_RESUME_ON_START", "1" if data.get("resume_on_start") else "0")
        if data.get("max_device_volume") is not None:
            _set_default("SLEEPSCAPE_MAX_DEVICE_VOLUME", str(data.get("max_device_volume")))
        _set_default("SLEEPSCAPE_DATA_DIR", "/data")
    if os.environ.get("SUPERVISOR_TOKEN"):
        _set_default("SLEEPSCAPE_HA_URL", "http://supervisor/core/api")
        _set_default("SLEEPSCAPE_HA_TOKEN", os.environ["SUPERVISOR_TOKEN"])
        _set_default("SLEEPSCAPE_USE_SIMULATOR", "0")
        _set_default("SLEEPSCAPE_DEV_OPEN_AUTH", "0")
        _set_default("SLEEPSCAPE_INGRESS_ALLOW_IP", "172.30.32.2")
        _set_default("SLEEPSCAPE_DATA_DIR", "/data")


def _set_default(name: str, value: str) -> None:
    os.environ.setdefault(name, value)
