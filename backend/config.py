"""Load configuration consistently, regardless of the working directory."""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=False)

def jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET_KEY", "")
    if len(secret) < 32 or secret == "super-secret-development-key":
        raise RuntimeError("Set JWT_SECRET_KEY to a random secret of at least 32 characters in backend/.env")
    return secret

def cloud_fallback_allowed() -> bool:
    return os.getenv("ALLOW_CLOUD_FALLBACK", "false").lower() == "true"
