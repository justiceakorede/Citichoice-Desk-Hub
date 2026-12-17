import base64
import hashlib
import hmac
import secrets
import struct
import time


SCRYPT_N = 1 << 15
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_BYTES = 32


def hash_password(password: str, min_length: int = 16) -> str:
    if len(password) < min_length or len(password) > 1024:
        raise ValueError(f"password must be between {min_length} and 1024 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                            maxmem=64 * 1024 * 1024, dklen=SCRYPT_BYTES)
    return f"scrypt${SCRYPT_N}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, n_text, salt_text, digest_text = encoded.split("$")
        n = int(n_text)
        salt, expected = bytes.fromhex(salt_text), bytes.fromhex(digest_text)
        if (algorithm != "scrypt" or n != SCRYPT_N
                or len(salt) != 16 or len(expected) != SCRYPT_BYTES or len(password) > 1024):
            return False
        actual = hashlib.scrypt(password.encode(), salt=salt, n=n, r=SCRYPT_R, p=SCRYPT_P,
                                maxmem=64 * 1024 * 1024, dklen=len(expected))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def valid_password_hash(encoded: str) -> bool:
    try:
        algorithm, n_text, salt_text, digest_text = encoded.split("$")
        n = int(n_text)
        return (algorithm == "scrypt" and n == SCRYPT_N
                and len(bytes.fromhex(salt_text)) == 16 and len(bytes.fromhex(digest_text)) == SCRYPT_BYTES)
    except (ValueError, TypeError):
        return False


def decode_totp_secret(secret: str) -> bytes:
    normalized = secret.strip().replace(" ", "").upper()
    decoded = base64.b32decode(normalized + "=" * (-len(normalized) % 8), casefold=True)
    if len(decoded) < 20:
        raise ValueError("TOTP secret must contain at least 160 bits")
    return decoded


def totp_counter(secret: str, code: str, timestamp: float | None = None) -> int | None:
    if len(code) != 6 or not code.isascii() or not code.isdigit():
        return None
    try:
        key = decode_totp_secret(secret)
    except (ValueError, TypeError):
        return None
    current = int((time.time() if timestamp is None else timestamp) // 30)
    match = None
    for counter in (current - 1, current, current + 1):
        digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
        offset = digest[-1] & 0x0F
        number = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
        if hmac.compare_digest(f"{number:06d}", code):
            match = counter
    return match
