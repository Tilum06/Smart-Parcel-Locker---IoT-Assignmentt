"""Deterministic RFC 6238 SHA1 tests; all secrets here are public test fixtures."""
import pytest

import backend.totp as totp


REFERENCE_BYTES = b'12345678901234567890'
REFERENCE_SECRET = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'
# RFC 6238 Appendix B (SHA1). Six-digit values are the same truncation modulo 10**6.
# https://www.rfc-editor.org/rfc/rfc6238.html#appendix-B
REFERENCE_VECTORS = [
    (59, '94287082', '287082'),
    (1111111109, '07081804', '081804'),
    (1111111111, '14050471', '050471'),
    (1234567890, '89005924', '005924'),
    (2000000000, '69279037', '279037'),
    (20000000000, '65353130', '353130'),
]


@pytest.mark.parametrize('timestamp,eight_digits,six_digits', REFERENCE_VECTORS)
def test_rfc6238_sha1_vectors(timestamp, eight_digits, six_digits):
    assert totp.generate_totp(REFERENCE_SECRET, timestamp, digits=8) == eight_digits
    assert totp.generate_totp(REFERENCE_SECRET, timestamp) == six_digits
    assert totp.verify_totp(REFERENCE_SECRET, six_digits, timestamp) == timestamp // 30


def test_generate_secret_uses_secure_rng_for_exactly_twenty_bytes(monkeypatch):
    calls = []

    def random_bytes(length):
        calls.append(length)
        return REFERENCE_BYTES

    monkeypatch.setattr(totp.secrets, 'token_bytes', random_bytes)
    first = totp.generate_secret()
    second = totp.generate_secret()
    assert calls == [20, 20]
    assert first == second == REFERENCE_SECRET
    assert len(first) == 32 and '=' not in first
    assert totp.decode_base32(first) == REFERENCE_BYTES


@pytest.mark.parametrize('plain,encoded', [
    (b'f', 'MY======'), (b'fo', 'MZXQ===='), (b'foo', 'MZXW6==='),
    (b'foob', 'MZXW6YQ='), (b'fooba', 'MZXW6YTB'), (b'foobar', 'MZXW6YTBOI======'),
    (REFERENCE_BYTES, REFERENCE_SECRET), (bytes(range(256)), None),
])
def test_base32_encoding_decoding(plain, encoded):
    canonical = totp.encode_base32(plain)
    assert totp.decode_base32(canonical) == plain
    assert totp.decode_base32(canonical.lower()) == plain
    if encoded is not None:
        assert canonical == encoded.rstrip('=')
        assert totp.decode_base32(encoded) == plain


def test_grouped_base32_matches_mobile_normalization():
    grouped = ' gezd gnbv\ngy3tqojq\tgezdgnbvgy3tqojq\r '
    assert totp.decode_base32(grouped) == REFERENCE_BYTES
    assert totp.generate_totp(grouped, 59) == '287082'


@pytest.mark.parametrize('secret', [
    None, 123, True, b'MY', '', ' \t\r\n', '=', 'A', 'AAA', 'AAAAAA',
    'M0', 'M1', 'M8', 'M9', 'MY=====', 'MY=======', 'MY=AAAAA',
    'MZXW6YTB=', 'MZ', 'MZ======', 'MY!', '🔑', 'ſA', 'MY\u00a0',
])
def test_invalid_base32_is_rejected_for_decode_generate_and_verify(secret):
    with pytest.raises(ValueError, match='Base32'):
        totp.decode_base32(secret)
    with pytest.raises(ValueError, match='Base32'):
        totp.generate_totp(secret, 59)
    with pytest.raises(ValueError, match='Base32'):
        totp.verify_totp(secret, '287082', 59)


@pytest.mark.parametrize('secret', [b'', '', None, 123, bytearray(b'key')])
def test_encode_requires_nonempty_bytes(secret):
    with pytest.raises(ValueError, match='nonempty bytes'):
        totp.encode_base32(secret)


@pytest.mark.parametrize('timestamp,step,code', [
    (0, 0, '755224'), (0.001, 0, '755224'), (29, 0, '755224'),
    (29.999, 0, '755224'), (30, 1, '287082'), (30.001, 1, '287082'),
    (59.999, 1, '287082'), (60, 2, '359152'),
])
def test_exact_thirty_second_boundaries(timestamp, step, code):
    assert totp.time_step(timestamp) == step
    assert totp.generate_totp(REFERENCE_SECRET, timestamp) == code
    assert totp.verify_totp(REFERENCE_SECRET, code, timestamp) == step


def test_leading_zeros_are_not_lost():
    assert totp.generate_totp(REFERENCE_SECRET, 1111111111) == '050471'
    assert totp.generate_totp(REFERENCE_SECRET, 1234567890) == '005924'
    assert totp.verify_totp(REFERENCE_SECRET, '050471', 1111111111) == 37037037
    assert totp.verify_totp(REFERENCE_SECRET, '50471', 1111111111) is None
    assert totp.verify_totp(REFERENCE_SECRET, 50471, 1111111111) is None


@pytest.mark.parametrize('otp', [
    None, 287082, True, 287082.0, b'287082', [], {}, '', '28708', '0287082',
    '94287082', ' 287082', '287082 ', '287082\n', '+287082', '287.82',
    'abcdef', '２８７０８２', '٢٨٧٠٨٢',
])
def test_malformed_otp_values_are_not_coerced(otp):
    assert totp.verify_totp(REFERENCE_SECRET, otp, 59) is None


def test_incorrect_expired_and_future_codes_are_rejected():
    assert totp.verify_totp(REFERENCE_SECRET, '000000', 59) is None
    assert totp.verify_totp(REFERENCE_SECRET, '755224', 30) is None
    assert totp.verify_totp(REFERENCE_SECRET, '287082', 29.999) is None
    assert totp.verify_totp(REFERENCE_SECRET, '287082', 60) is None
    assert totp.verify_totp(REFERENCE_SECRET, '359152', 59.999) is None
    other_secret = totp.encode_base32(b'abcdefghijklmnopqrst')
    assert totp.verify_totp(other_secret, '287082', 59) is None


@pytest.mark.parametrize('window', [-1, 1, 2, None, '0', 0.0, False])
def test_nonzero_or_malformed_windows_are_rejected(window):
    with pytest.raises(ValueError, match='window=0'):
        totp.verify_totp(REFERENCE_SECRET, '287082', 59, window=window)


def test_zero_window_returns_step_and_leaves_replay_enforcement_to_caller():
    assert totp.verify_totp(REFERENCE_SECRET, '287082', 59, window=0) == 1
    assert totp.verify_totp(REFERENCE_SECRET, '287082', 59, window=0) == 1
    assert totp.verify_totp(REFERENCE_SECRET, '755224', 0) == 0


@pytest.mark.parametrize('timestamp', [
    None, '59', True, False, -1, -0.001, float('nan'), float('inf'), float('-inf'),
    30 * (1 << 64), 10 ** 400,
])
def test_invalid_timestamps(timestamp):
    with pytest.raises(ValueError, match='timestamp'):
        totp.time_step(timestamp)
    with pytest.raises(ValueError, match='timestamp'):
        totp.generate_totp(REFERENCE_SECRET, timestamp)
    with pytest.raises(ValueError, match='timestamp'):
        totp.verify_totp(REFERENCE_SECRET, '287082', timestamp)


def test_counter_is_not_truncated_to_thirty_two_bits():
    # Independently recorded HMAC-SHA1 result for counter 0x0000000100000001.
    timestamp = 0x1_0000_0001 * 30
    assert totp.time_step(timestamp) == 0x1_0000_0001
    assert totp.generate_totp(REFERENCE_SECRET, timestamp) == '108930'


@pytest.mark.parametrize('digits', [0, 5, 7, 9, None, True, 6.0])
def test_unsupported_generation_digit_options(digits):
    with pytest.raises(ValueError, match='digit'):
        totp.generate_totp(REFERENCE_SECRET, 59, digits=digits)


def test_verification_uses_constant_time_comparison(monkeypatch):
    comparisons = []
    compare = totp.hmac.compare_digest

    def track_compare(supplied, expected):
        comparisons.append((supplied, expected))
        return compare(supplied, expected)

    monkeypatch.setattr(totp.hmac, 'compare_digest', track_compare)
    assert totp.verify_totp(REFERENCE_SECRET, '287082', 59) == 1
    assert totp.verify_totp(REFERENCE_SECRET, '000000', 59) is None
    assert comparisons == [('287082', '287082'), ('000000', '287082')]
