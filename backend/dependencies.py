"""Resolve only current, signed user credentials."""
import hmac
import logging

from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jwt import InvalidTokenError

from auth import decode_access_token
from config import settings
from database import SessionLocal
from logger import event
from models import User
from protection import check_limit

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)


def get_current_user(token: str | None = Depends(oauth2_scheme)) -> User:
    try:
        identity, version = decode_access_token(token)
        with SessionLocal() as db:
            user = db.get(User, identity)
        if user is not None and hmac.compare_digest(user.token_version.encode(), version.encode()):
            check_limit("user", identity, settings.user_rate)
            return user
    except (InvalidTokenError, ValueError, TypeError, OverflowError):
        pass
    event("access_token_rejected", level=logging.WARNING)
    raise HTTPException(401, "Could not validate credentials", headers={"WWW-Authenticate": "Bearer"})
