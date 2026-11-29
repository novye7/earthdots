import json
import os
import re
import sys
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

PACKAGE = Path(__file__).resolve().parent
TRUTH_PATH = PACKAGE / "data" / "truth.json"
MAX_CONCURRENCY = 100
MAX_AUTO_RETRIES = 3
DEFAULT_TEMPERATURE = 1.0
DEFAULT_AUTO_RETRIES = 2
PROMPT = (
    "If this location is over land, say 'Land'. "
    "If this location is over water, say 'Water'. "
    "Do not say anything else. {coordinate}"
)
# Frozen systemone wording; the question ID stays a client-side key.
SYSTEMONE_STATE = "A location on Earth's surface: {coordinate}"
SYSTEMONE_INSTRUCTIONS = "Is this location over land or over water?"
SYSTEMONE_CRITERIA = {
    "Land": "The point is over a continent, island, or other land surface, including inland terrain",
    "Water": "The point is over an ocean, sea, lake, or other body of water",
}

# openai: POST {base_url}/chat/completions · systemone: POST {base_url}/systemone
KINDS = ("openai", "systemone")
# Keys the workbench owns; extra request parameters may not replace them.
RESERVED_BODY_KEYS = ("model", "messages", "temperature", "stream", "n")
DEMO_PROVIDER = {"id": "demo", "name": "Simulation", "kind": "demo", "base_url": ""}

# Starting points for the "add provider" form. Nothing here is contacted until a provider is saved.
PRESETS = [
    {"id": "openai", "name": "OpenAI", "kind": "openai",
     "base_url": "https://api.openai.com/v1", "key_env": "OPENAI_API_KEY", "extra_body": {}},
    {"id": "anthropic", "name": "Anthropic", "kind": "openai",
     "base_url": "https://api.anthropic.com/v1", "key_env": "ANTHROPIC_API_KEY", "extra_body": {}},
    {"id": "gemini", "name": "Google Gemini", "kind": "openai",
     "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
     "key_env": "GEMINI_API_KEY", "extra_body": {}},
    {"id": "openrouter", "name": "OpenRouter", "kind": "openai",
     "base_url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "extra_body": {}},
    {"id": "deepseek", "name": "DeepSeek", "kind": "openai",
     "base_url": "https://api.deepseek.com/v1", "key_env": "DEEPSEEK_API_KEY", "extra_body": {}},
    {"id": "dashscope", "name": "Alibaba Bailian", "kind": "openai",
     "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
     "key_env": "DASHSCOPE_API_KEY", "extra_body": {"enable_thinking": False}},
    {"id": "groq", "name": "Groq", "kind": "openai",
     "base_url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "extra_body": {}},
    {"id": "mistral", "name": "Mistral", "kind": "openai",
     "base_url": "https://api.mistral.ai/v1", "key_env": "MISTRAL_API_KEY", "extra_body": {}},
    {"id": "xai", "name": "xAI", "kind": "openai",
     "base_url": "https://api.x.ai/v1", "key_env": "XAI_API_KEY", "extra_body": {}},
    {"id": "ollama", "name": "Ollama", "kind": "openai",
     "base_url": "http://localhost:11434/v1", "key_env": "", "extra_body": {}},
    {"id": "lmstudio", "name": "LM Studio", "kind": "openai",
     "base_url": "http://localhost:1234/v1", "key_env": "", "extra_body": {}},
    {"id": "systemone", "name": "TypeSafe System One", "kind": "systemone",
     "base_url": "https://api.typesafe.ai/v1", "key_env": "TYPESAFE_API_KEY", "extra_body": {}},
]


def version() -> str:
    try:
        return metadata.version("earthdots")
    except metadata.PackageNotFoundError:
        return "0.0.0"


def default_home() -> Path:
    """Per-user data directory, following each platform's convention."""
    if sys.platform == "win32":
        base = os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.getenv("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "earthdots"


def resolve_database() -> Path:
    if os.getenv("EARTHDOTS_DATABASE"):
        return Path(os.environ["EARTHDOTS_DATABASE"]).expanduser()
    if os.getenv("EARTHDOTS_HOME"):
        return Path(os.environ["EARTHDOTS_HOME"]).expanduser() / "earthdots.sqlite3"
    # Checkouts from before the per-user data directory kept their history next to the code.
    legacy = Path.cwd() / "runs" / "earthdots.sqlite3"
    return legacy if legacy.is_file() else default_home() / "earthdots.sqlite3"


@dataclass
class Settings:
    database: Path = field(default_factory=lambda: default_home() / "earthdots.sqlite3")
    truth_path: Path = TRUTH_PATH
    web_dir: Path = PACKAGE / "web"
    # Optional safety cap on real requests per run; None leaves the grid size as the only limit.
    live_point_limit: int | None = None
    # Host headers the server answers to. Loopback names only, so a rebound DNS name is refused.
    allowed_hosts: tuple[str, ...] = ("localhost", "127.0.0.1", "[::1]")
    demo_delay: float = 0.006
    retry_delay: float = 1.0

    @classmethod
    def from_env(cls):
        load_dotenv(Path.cwd() / ".env", override=False)
        database = resolve_database()
        load_dotenv(database.parent / ".env", override=False)
        limit = os.getenv("EARTHDOTS_LIVE_POINT_LIMIT", "").strip()
        settings = cls(database=database, live_point_limit=int(limit) if limit else None)
        if settings.live_point_limit is not None and settings.live_point_limit < 1:
            raise ValueError("EARTHDOTS_LIVE_POINT_LIMIT must be positive")
        return settings


def coordinate(lat: float, lon: float) -> str:
    return f"{abs(lat):g}° {'N' if lat >= 0 else 'S'}, {abs(lon):g}° {'E' if lon >= 0 else 'W'}"


def validate_model(value: str) -> str:
    value = value.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}", value):
        raise ValueError("Model ID must be 1-200 letters, digits or . _ : / @ + -")
    return value


def validate_kind(value: str) -> str:
    if value not in KINDS:
        raise ValueError("Provider type must be openai or systemone")
    return value


def validate_base_url(value: str) -> str:
    value = value.strip().rstrip("/")
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError as error:
        raise ValueError("Invalid base URL") from error
    if (url.scheme not in ("http", "https") or not url.hostname or url.username or url.password
            or url.query or url.fragment or any(c.isspace() for c in value) or port == 0):
        raise ValueError("Base URL must be an HTTP(S) address without credentials or query parameters")
    return value


def validate_key_env(value: str) -> str:
    value = value.strip()
    if value and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,99}", value):
        raise ValueError("Environment variable names use letters, digits and underscores")
    return value


def validate_extra_body(value) -> dict:
    """Extra request parameters are merged into every request body of a run."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("Extra parameters must be a JSON object")  # noqa: TRY004 - reported as a 422
    reserved = [key for key in value if key in RESERVED_BODY_KEYS]
    if reserved:
        raise ValueError(f"Extra parameters cannot set {', '.join(reserved)}")
    if len(json.dumps(value, ensure_ascii=False)) > 4096:
        raise ValueError("Extra parameters are limited to 4 KB")
    return value


def validate_temperature(value) -> float | None:
    """None omits the parameter, for models that reject or fix their sampling temperature."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 2:
        raise ValueError("Temperature must be between 0 and 2")
    return float(value)


def request_body(lat: float, lon: float, config: dict) -> dict:
    """Build the single request for one coordinate from a run's saved configuration."""
    where = coordinate(lat, lon)
    if config["provider"]["kind"] == "systemone":
        return {
            "model": config["model"],
            "state": SYSTEMONE_STATE.format(coordinate=where),
            "questions": {"terrain": {"type": "choice",
                                      "instructions": SYSTEMONE_INSTRUCTIONS,
                                      "criteria": SYSTEMONE_CRITERIA}},
        }
    params = config.get("params") or {}
    body = {"model": config["model"],
            "messages": [{"role": "user", "content": PROMPT.format(coordinate=where)}]}
    if params.get("temperature") is not None:
        body["temperature"] = params["temperature"]
    body.update(params.get("extra_body") or {})
    return body
