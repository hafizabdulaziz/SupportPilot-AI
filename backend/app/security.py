import argon2
from argon2.exceptions import VerifyMismatchError, HashingError
import logging

logger = logging.getLogger(__name__)

# Initialize Argon2id PasswordHasher with OWASP recommended parameters:
# - memory_cost: 65536 KiB (64 MB)
# - time_cost: 3 iterations
# - parallelism: 4 lanes
hasher = argon2.PasswordHasher(
    memory_cost=65536,
    time_cost=3,
    parallelism=4,
    hash_len=32,
    salt_len=16
)

def hash_password(password: str) -> str:
    """
    Hashes a plaintext password using Argon2id.
    Never logs plaintext passwords or resulting hashes.
    """
    if not password or not isinstance(password, str):
        raise ValueError("Password must be a non-empty string.")
    try:
        return hasher.hash(password)
    except HashingError as e:
        logger.error("Password hashing failed securely.")
        raise RuntimeError("Failed to securely hash password.") from e

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verifies a plaintext password against an Argon2id hash.
    Returns True if valid, False otherwise. Secure against timing attacks.
    """
    if not plain_password or not hashed_password:
        return False
    try:
        hasher.verify(hashed_password, plain_password)
        return True
    except VerifyMismatchError:
        return False
    except Exception as e:
        logger.error("Error during password verification.")
        return False

def check_needs_rehash(hashed_password: str) -> bool:
    """
    Checks if the password hash uses outdated parameters and needs rehashing.
    """
    try:
        return hasher.check_needs_rehash(hashed_password)
    except Exception:
        return False
