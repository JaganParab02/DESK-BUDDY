"""Password hashing and short-lived user access tokens."""
from datetime import datetime, timedelta, timezone
import jwt
from jwt import InvalidTokenError
from passlib.context import CryptContext
from config import jwt_secret, settings

SECRET_KEY = jwt_secret()
ALGORITHM = "HS256"
ISSUER = "deskbuddy"
AUDIENCE = "deskbuddy-api"
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    if "\x00" in plain_password or len(plain_password.encode("utf-8")) > 72:
        pwd_context.dummy_verify()
        return False
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    if len(password.encode("utf-8")) > 72:
        raise ValueError("Password exceeds the bcrypt 72-byte limit")
    return pwd_context.hash(password)

def create_access_token(user_id: int, version: str, expires_delta: timedelta | None = None) -> str:
    now = datetime.now(timezone.utc)
    duration = expires_delta if expires_delta is not None else timedelta(minutes=settings.jwt_minutes)
    payload = {"sub": str(user_id), "ver": version, "iat": now, "nbf": now, "exp": now + duration,
               "iss": ISSUER, "aud": AUDIENCE}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str):
    if not token or len(token) > 2048 or not token.isascii():
        raise InvalidTokenError("Invalid access token")
    claims = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], issuer=ISSUER, audience=AUDIENCE,
                        options={"require": ["iat", "nbf", "exp", "sub", "iss", "aud", "ver"],
                                 "strict_aud": True})
    subject = claims["sub"]
    version = claims.get("ver")
    now = int(datetime.now(timezone.utc).timestamp())
    if (not subject.isascii() or not subject.isdecimal() or len(subject) > 18 or
            not isinstance(version, str) or len(version) > 64 or
            any(type(claims[claim]) is not int for claim in ("iat", "nbf", "exp")) or
            not claims["iat"] <= now < claims["exp"]):
        raise InvalidTokenError("Invalid access token")
    return int(subject), version
