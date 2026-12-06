"""Standalone RFC 6238 HMAC-SHA1 helpers; timestamps are Unix seconds, not milliseconds.

Callers supply the trusted server timestamp so generation and verification are pure.
Verification returns the matched step or None. It does not persist or consume steps;
future replay protection must atomically consume the returned step in the database.
"""
import base64
import binascii
import hashlib
import hmac
import math
import re
import secrets


SECRET_BYTES = 20
DIGITS = 6
PERIOD_SECONDS = 30
_WHITESPACE = str.maketrans('', '', ' \t\r\n')


def encode_base32(secret: bytes) -> str:
    """Encode nonempty key bytes as uppercase, unpadded RFC 4648 Base32."""
    if not isinstance(secret, bytes) or not secret:
        raise ValueError('Secret must be nonempty bytes')
    return base64.b32encode(secret).decode('ascii').rstrip('=')


def decode_base32(secret: str) -> bytes:
    """Decode canonical padded/unpadded Base32, accepting lowercase and ASCII spacing.

    Reject invalid alphabet, padding, lengths and nonzero unused bits. Errors never
    include the supplied secret. Key-length policy belongs to future provisioning.
    """
    if not isinstance(secret, str) or re.fullmatch(r'[A-Za-z2-7= \t\r\n]+', secret) is None:
        raise ValueError('Invalid Base32 secret')
    normalized = secret.translate(_WHITESPACE).upper()
    if re.fullmatch(r'[A-Z2-7]+={0,6}', normalized) is None:
        raise ValueError('Invalid Base32 secret')
    data = normalized.rstrip('=')
    padded = data + '=' * (-len(data) % 8)
    if '=' in normalized and normalized != padded:
        raise ValueError('Invalid Base32 padding')
    try:
        decoded = base64.b32decode(padded)
    except binascii.Error:
        raise ValueError('Invalid Base32 secret') from None
    # b32decode alone accepts noncanonical trailing pad bits, e.g. MZ instead of MY.
    if not decoded or encode_base32(decoded) != data:
        raise ValueError('Invalid Base32 secret')
    return decoded


def generate_secret() -> str:
    """Generate a fresh 160-bit secret with the operating system's secure RNG."""
    return encode_base32(secrets.token_bytes(SECRET_BYTES))


def time_step(timestamp: int | float) -> int:
    """Return floor(timestamp / 30), bounded to RFC HOTP's unsigned 64-bit counter."""
    if (isinstance(timestamp, bool) or not isinstance(timestamp, (int, float))
            or timestamp < 0 or (isinstance(timestamp, float) and not math.isfinite(timestamp))):
        raise ValueError('Invalid Unix timestamp')
    step = int(timestamp // PERIOD_SECONDS)
    if step >= 1 << 64:
        raise ValueError('Invalid Unix timestamp')
    return step


def _code_for_step(key: bytes, step: int, digits: int) -> str:
    digest = hmac.new(key, step.to_bytes(8, 'big'), hashlib.sha1).digest()
    offset = digest[-1] & 0x0f
    binary = int.from_bytes(digest[offset:offset + 4], 'big') & 0x7fffffff
    return str(binary % (10 ** digits)).zfill(digits)


def generate_totp(secret: str, timestamp: int | float, *, digits: int = DIGITS) -> str:
    """Generate six digits by default; eight digits support exact RFC reference tests.

    Algorithm, T0=0 and period=30 are fixed. Verification always requires six digits.
    """
    if type(digits) is not int or digits not in (6, 8):
        raise ValueError('Unsupported TOTP digit count')
    return _code_for_step(decode_base32(secret), time_step(timestamp), digits)


def verify_totp(secret: str, otp: str, timestamp: int | float, *, window: int = 0) -> int | None:
    """Return the current matched step, or None for malformed/incorrect OTPs.

    Invalid secrets, timestamps or unsupported windows raise ValueError. Only window=0
    is supported: no previous or next step is accepted. Check the result with
    ``is not None`` because step zero is a valid match. No replay state is kept here.
    """
    if type(window) is not int or window != 0:
        raise ValueError('Only current-step verification (window=0) is supported')
    key = decode_base32(secret)
    step = time_step(timestamp)
    if not isinstance(otp, str) or re.fullmatch(r'[0-9]{6}', otp) is None:
        return None
    expected = _code_for_step(key, step, DIGITS)
    return step if hmac.compare_digest(otp, expected) else None
