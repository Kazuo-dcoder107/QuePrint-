import os
from pathlib import Path

BACKEND_URL = os.getenv(
    "QUEPRINT_BACKEND_URL",
    "http://127.0.0.1:8000"
).rstrip("/")

AGENT_ID = os.getenv(
    "QUEPRINT_AGENT_ID",
    "queprint-windows-agent-01"
)

AGENT_KEY = os.getenv("QUEPRINT_PRINT_AGENT_KEY", "").strip()

PRINTER_NAME = os.getenv(
    "QUEPRINT_PRINTER_NAME",
    "HP Smart Tank 210-220 series [HP8F59FC]"
)

SUMATRA_PATH = Path(
    os.getenv(
        "SUMATRA_PATH",
        str(Path(os.environ["LOCALAPPDATA"]) / "SumatraPDF" / "SumatraPDF.exe")
    )
)

POLL_INTERVAL = 5
REQUEST_TIMEOUT = 30
PRINT_TIMEOUT = 600
