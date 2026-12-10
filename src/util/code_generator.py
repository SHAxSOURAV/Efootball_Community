import secrets
import time


def code_generator(minutes: int = 5) -> tuple[str, float]:
    """Returns a cryptographically secure 6-digit OTP and its expiry timestamp in ms."""
    code = str(100000 + secrets.randbelow(900000))
    expired_at = time.time() * 1000 + minutes * 60 * 1000
    return code, expired_at
