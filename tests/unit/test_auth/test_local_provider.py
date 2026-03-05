"""Unit tests for auth_service.providers.local — Argon2id password hashing."""

from __future__ import annotations

import pytest

from auth_service.providers.local import hash_password, verify_password

# ===================================================================
# hash_password
# ===================================================================


@pytest.mark.unit
class TestHashPassword:
    """Tests for hash_password()."""

    def test_returns_hash_string(self) -> None:
        result = hash_password("mySecurePassword123!")
        assert isinstance(result, str)
        assert len(result) > 0

    def test_hash_differs_from_input(self) -> None:
        plain = "mySecurePassword123!"
        hashed = hash_password(plain)
        assert hashed != plain

    def test_hash_starts_with_argon2id_prefix(self) -> None:
        hashed = hash_password("password")
        assert hashed.startswith("$argon2id$")

    def test_different_calls_produce_different_hashes(self) -> None:
        """Each call should use a random salt, producing unique hashes."""
        h1 = hash_password("samePassword")
        h2 = hash_password("samePassword")
        assert h1 != h2

    def test_rejects_ms_prefix(self) -> None:
        """Passwords starting with 'ms_' are reserved for API keys."""
        with pytest.raises(ValueError, match="ms_"):
            hash_password("ms_some_api_key_value")

    def test_rejects_ms_prefix_exact(self) -> None:
        with pytest.raises(ValueError):
            hash_password("ms_")

    def test_allows_passwords_containing_ms_not_at_start(self) -> None:
        """'ms_' in the middle or end is fine."""
        result = hash_password("my_ms_password")
        assert isinstance(result, str)

    def test_empty_password(self) -> None:
        """Empty string is technically hashable (no ms_ prefix)."""
        result = hash_password("")
        assert isinstance(result, str)
        assert result.startswith("$argon2id$")


# ===================================================================
# verify_password
# ===================================================================


@pytest.mark.unit
class TestVerifyPassword:
    """Tests for verify_password()."""

    def test_correct_password_returns_true(self) -> None:
        plain = "correct-password-42"
        hashed = hash_password(plain)
        assert verify_password(plain, hashed) is True

    def test_wrong_password_returns_false(self) -> None:
        hashed = hash_password("correct-password")
        assert verify_password("wrong-password", hashed) is False

    def test_similar_password_returns_false(self) -> None:
        hashed = hash_password("Password123")
        assert verify_password("Password124", hashed) is False
        assert verify_password("password123", hashed) is False

    def test_empty_password_verify(self) -> None:
        hashed = hash_password("")
        assert verify_password("", hashed) is True
        assert verify_password("notempty", hashed) is False


# ===================================================================
# Round-trip: hash then verify
# ===================================================================


@pytest.mark.unit
class TestHashVerifyRoundTrip:
    """Round-trip tests: hash_password -> verify_password."""

    @pytest.mark.parametrize(
        "plain",
        [
            "simplepassword",
            "P@ssw0rd!#$%",
            "very-long-password-" * 10,
            "unicode-password-\u00e9\u00e0\u00fc",
            "12345678",
            "a",
        ],
    )
    def test_round_trip_various_passwords(self, plain: str) -> None:
        hashed = hash_password(plain)
        assert verify_password(plain, hashed) is True
        assert verify_password(plain + "x", hashed) is False

    def test_round_trip_multiple_hashes_same_password(self) -> None:
        """Multiple hashes of the same password should all verify."""
        plain = "roundtrip-test"
        hashes = [hash_password(plain) for _ in range(5)]
        # All hashes are different (random salt)
        assert len(set(hashes)) == 5
        # But all verify correctly
        for h in hashes:
            assert verify_password(plain, h) is True
