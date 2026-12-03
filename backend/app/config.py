import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
ROOT = Path(__file__).resolve().parents[2]


def _bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg2://queprint:queprint@localhost:5432/queprint")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
TOKEN_HOURS = int(os.getenv("TOKEN_HOURS", "12"))
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:8000").split(",") if o.strip()]
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@queprint.app")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "ChangeMe123!")
ADMIN_NAME = os.getenv("ADMIN_NAME", "Shop Admin")

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", ROOT / "backend" / "storage"))
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY", "").strip()
SUPABASE_STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "queprint-document").strip()
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "supabase").strip().lower()
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "25"))
MAX_PAGES = int(os.getenv("MAX_PAGES", "500"))
CLAMSCAN = _bool("CLAMSCAN")

PRINTER_MODE = os.getenv("PRINTER_MODE", "simulate").strip().lower()  # simulate | cups | windows_agent
PRINTER_NAME = os.getenv("PRINTER_NAME", "")
PRINT_AGENT_KEY = os.getenv("PRINT_AGENT_KEY", "").strip()
MAX_ACTIVE_PRINTING = int(os.getenv("MAX_ACTIVE_PRINTING", "3"))
DISPATCH_INTERVAL = int(os.getenv("DISPATCH_INTERVAL", "5"))

MIN_PICKUP_MINUTES = int(os.getenv("MIN_PICKUP_MINUTES", "30"))
SHOP_NAME = os.getenv("SHOP_NAME", "QuePrint")
FRONTEND_DIR = ROOT / "frontend"

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", "").strip()
SMTP_USE_TLS = _bool("SMTP_USE_TLS", True)