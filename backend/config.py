"""Load configuration consistently, regardless of the working directory."""
import os
from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=False)

def jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET_KEY", "")
    if len(secret) < 32 or secret == "super-secret-development-key":
        raise RuntimeError("Set JWT_SECRET_KEY to a random secret of at least 32 characters in backend/.env")
    return secret


def integer(name, default, minimum, maximum):
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        value = 0
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} must be an integer between {minimum} and {maximum}")
    return value


def flag(name, default):
    value = os.getenv(name, str(default)).lower()
    if value not in {"true", "false"}:
        raise RuntimeError(f"{name} must be true or false")
    return value == "true"


def entries(name):
    return tuple(value.strip() for value in os.getenv(name, "").split(",") if value.strip())


@dataclass(frozen=True)
class Settings:
    production: bool
    registration_open: bool
    proxy_ips: tuple[str, ...]
    hosts: tuple[str, ...]
    origins: tuple[str, ...]
    log_level: str
    jwt_minutes: int
    body_bytes: int
    body_seconds: int
    http_concurrency: int
    api_rate: int
    auth_rate: int
    auth_account_rate: int
    user_rate: int
    command_rate: int
    device_rate: int
    socket_rate: int
    socket_message_rate: int
    limiter_keys: int
    rate_window: int
    socket_bytes: int
    socket_capacity: int
    socket_idle: int
    socket_lifetime: int
    command_timeout: int
    inference_timeout: int


def load_settings():
    mode = os.getenv("DESKBUDDY_MODE", "development")
    if mode not in {"development", "production"}:
        raise RuntimeError("DESKBUDDY_MODE must be development or production")
    production = mode == "production"
    hosts = entries("ALLOWED_HOSTS")
    origins = entries("CORS_ORIGINS")
    proxy_ips = entries("TRUSTED_PROXY_IPS")
    if production:
        secret = jwt_secret()
        if len(secret) < 43 or len(set(secret)) < 16 or secret != secret.strip():
            raise RuntimeError("Production JWT_SECRET_KEY must be generated with secrets.token_urlsafe(48)")
        if not hosts or not proxy_ips or any(host in {"localhost", "127.0.0.1"} for host in hosts):
            raise RuntimeError("Production requires public ALLOWED_HOSTS and explicit TRUSTED_PROXY_IPS")
        database = os.getenv("DATABASE_URL", "")
        if database.startswith(("postgresql://", "postgresql+psycopg://")):
            if not urlsplit(database).hostname:
                raise RuntimeError("Production DATABASE_URL requires a PostgreSQL host")
        elif not database.startswith("sqlite:///") or not Path(database.removeprefix("sqlite:///")).is_absolute() or "?" in database:
            raise RuntimeError("Production DATABASE_URL must name an absolute SQLite file or PostgreSQL server")
    if any(not host.isascii() or not all(char.isalnum() or char in ".-" for char in host) for host in hosts):
        raise RuntimeError("ALLOWED_HOSTS accepts exact hostnames only")
    for address in proxy_ips:
        try:
            ip_address(address)
        except ValueError:
            raise RuntimeError("TRUSTED_PROXY_IPS accepts exact IP addresses only") from None
    for origin in origins:
        try:
            url = urlsplit(origin)
            port = url.port
        except ValueError:
            raise RuntimeError("CORS_ORIGINS must contain exact origins") from None
        if (not url.hostname or url.scheme not in ({"https"} if production else {"http", "https"})
                or url.username is not None or url.path or url.query or url.fragment
                or url.netloc != url.hostname + (f":{port}" if port is not None else "")):
            raise RuntimeError("CORS_ORIGINS must contain exact origins")
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise RuntimeError("Invalid LOG_LEVEL")
    return Settings(
        production=production,
        registration_open=flag("REGISTRATION_OPEN", not production),
        proxy_ips=proxy_ips,
        hosts=hosts,
        origins=origins,
        log_level=level,
        jwt_minutes=integer("JWT_MINUTES", 30, 1, 60),
        body_bytes=integer("HTTP_MAX_BODY_BYTES", 16384, 1024, 1048576),
        body_seconds=integer("HTTP_BODY_TIMEOUT", 10, 1, 60),
        http_concurrency=integer("HTTP_CONCURRENCY", 64, 2, 256),
        api_rate=integer("API_RATE", 180, 1, 10000),
        auth_rate=integer("AUTH_RATE", 20, 1, 1000),
        auth_account_rate=integer("AUTH_ACCOUNT_RATE", 10, 1, 1000),
        user_rate=integer("USER_RATE", 120, 1, 10000),
        command_rate=integer("COMMAND_RATE", 30, 1, 1000),
        device_rate=integer("DEVICE_RATE", 30, 1, 1000),
        socket_rate=integer("WS_CONNECT_RATE", 30, 1, 1000),
        socket_message_rate=integer("WS_MESSAGE_RATE", 180, 1, 10000),
        limiter_keys=integer("RATE_LIMIT_KEYS", 8192, 16, 65536),
        rate_window=integer("RATE_LIMIT_WINDOW", 60, 1, 3600),
        socket_bytes=integer("WS_MAX_BYTES", 262144, 1024, 1048576),
        socket_capacity=integer("WS_CAPACITY", 128, 1, 1024),
        socket_idle=integer("WS_IDLE_TIMEOUT", 75, 25, 600),
        socket_lifetime=integer("WS_LIFETIME", 86400, 60, 604800),
        command_timeout=integer("COMMAND_TIMEOUT", 30, 1, 55),
        inference_timeout=integer("INFERENCE_TIMEOUT", 30, 1, 120),
    )


settings = load_settings()


def service_role():
    role = os.getenv("DESKBUDDY_ROLE", "all")
    if role not in {"all", "api", "gateway"}:
        raise RuntimeError("DESKBUDDY_ROLE must be all, api or gateway")
    return role


def cloud_fallback_allowed() -> bool:
    return flag("ALLOW_CLOUD_FALLBACK", False)
