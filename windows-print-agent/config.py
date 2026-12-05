"""Configuration for the QuePrint Windows Print Agent."""
import os
from pathlib import Path
from urllib.parse import urlsplit


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        raise RuntimeError(f"{name} must be a positive integer.")
    if value <= 0:
        raise RuntimeError(f"{name} must be a positive integer.")
    return value


BACKEND_URL = os.getenv(
    "QUEPRINT_BACKEND_URL",
    "http://127.0.0.1:8000",
).strip().rstrip("/")

AGENT_ID = os.getenv(
    "QUEPRINT_AGENT_ID",
    "queprint-windows-agent-01",
).strip()

AGENT_KEY = os.getenv("QUEPRINT_PRINT_AGENT_KEY", "").strip()

# Leave empty to use this PC's Windows default printer (resolved at startup).
PRINTER_NAME = os.getenv("QUEPRINT_PRINTER_NAME", "").strip()

_local_app_data = os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
SUMATRA_PATH = Path(
    os.getenv(
        "SUMATRA_PATH",
        str(Path(_local_app_data) / "SumatraPDF" / "SumatraPDF.exe"),
    )
).expanduser()

POLL_INTERVAL = _positive_int("QUEPRINT_POLL_INTERVAL", 5)
REQUEST_TIMEOUT = _positive_int("QUEPRINT_REQUEST_TIMEOUT", 30)
DOWNLOAD_TIMEOUT = _positive_int("QUEPRINT_DOWNLOAD_TIMEOUT", 120)
PRINT_TIMEOUT = _positive_int("QUEPRINT_PRINT_TIMEOUT", 600)
MAX_DOWNLOAD_MB = _positive_int("QUEPRINT_MAX_DOWNLOAD_MB", 100)


def validate_transport() -> None:
    """Require TLS whenever the agent talks to a non-local backend."""
    parsed = urlsplit(BACKEND_URL)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise RuntimeError("QUEPRINT_BACKEND_URL must be a valid HTTP(S) URL.")

    is_local = parsed.hostname.lower() in {"localhost", "127.0.0.1", "::1"}
    if not is_local and parsed.scheme != "https":
        raise RuntimeError(
            "QUEPRINT_BACKEND_URL must use HTTPS when connecting to a remote server."
        )

    if parsed.username or parsed.password:
        raise RuntimeError("Do not put credentials in QUEPRINT_BACKEND_URL.")