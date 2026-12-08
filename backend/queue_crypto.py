"""Private, short-lived encrypted envelopes for PostgreSQL coordination."""
import base64
import json
import os
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


@lru_cache(maxsize=1)
def cipher():
    raw = os.getenv("QUEUE_ENCRYPTION_KEY", "")
    try:
        key = base64.b64decode(raw + "=", altchars=b"-_", validate=True)
    except ValueError:
        key = b""
    if len(raw) != 43 or len(key) != 32 or len(set(key)) < 12:
        raise RuntimeError("QUEUE_ENCRYPTION_KEY must be a dedicated secrets.token_urlsafe(32) key")
    return AESGCM(key)


def seal(kind, identity, value):
    nonce = os.urandom(12)
    return nonce + cipher().encrypt(nonce, json.dumps(value, allow_nan=False).encode(),
                                    f"deskbuddy-v24:{kind}:{identity}".encode())


def reveal(kind, identity, sealed):
    return json.loads(cipher().decrypt(sealed[:12], sealed[12:],
                                       f"deskbuddy-v24:{kind}:{identity}".encode()))
