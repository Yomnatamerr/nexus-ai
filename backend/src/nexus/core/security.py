import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_password_hasher = PasswordHasher()
_dummy_hash = _password_hasher.hash(secrets.token_urlsafe(32))


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        verified = _password_hasher.verify(password_hash or _dummy_hash, password)
    except (InvalidHashError, VerificationError, ValueError):
        return False
    return verified and password_hash is not None
