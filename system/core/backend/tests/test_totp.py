"""Authenticator codes (RFC 6238) for the admin panel's second step (E1-12)."""
import base64

from app.platform.auth import totp

# RFC 6238 appendix B: SHA-1, the ASCII key "12345678901234567890"; its 8-digit codes cut to 6.
RFC_KEY = base64.b32encode(b"12345678901234567890").decode()
RFC_CODES = {59: "287082", 1111111109: "081804", 1111111111: "050471", 1234567890: "005924",
             2000000000: "279037", 20000000000: "353130"}


def test_codes_match_the_rfc_test_vectors():
    for seconds, code in RFC_CODES.items():
        assert totp.code_at(RFC_KEY, totp.current_step(seconds)) == code


def test_one_step_of_clock_drift_either_way_and_no_more():
    now = 1111111111
    step = totp.current_step(now)
    for drift in (-1, 0, 1):
        assert totp.matching_step(RFC_KEY, totp.code_at(RFC_KEY, step + drift), now) == step + drift
    for drift in (-2, 2):
        assert totp.matching_step(RFC_KEY, totp.code_at(RFC_KEY, step + drift), now) is None


def test_only_six_digits_count():
    code = totp.code_at(RFC_KEY, totp.current_step(59))
    assert totp.matching_step(RFC_KEY, f"{code[:3]} {code[3:]}", 59) is not None  # spaced as apps show it
    for bad in ("", "28708", "2870822", "28708x", "２８７０８２"):
        assert totp.matching_step(RFC_KEY, bad, 59) is None


def test_new_keys_are_160_random_bits_in_base32():
    keys = {totp.new_secret() for _ in range(20)}
    assert len(keys) == 20 and all(len(base64.b32decode(k)) == 20 for k in keys)
