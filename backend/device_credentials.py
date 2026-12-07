"""Only store digests of high-entropy device credentials."""
import hashlib
import hmac
import secrets

PREFIX = "sha256:"

def create_device_token() -> str:
    return secrets.token_urlsafe(32)

def hash_device_token(token: str) -> str:
    return PREFIX + hashlib.sha256(token.encode("utf-8")).hexdigest()

def verify_device_token(token: str, stored_digest: str) -> bool:
    return isinstance(stored_digest, str) and stored_digest.startswith(PREFIX) and hmac.compare_digest(hash_device_token(token), stored_digest)
