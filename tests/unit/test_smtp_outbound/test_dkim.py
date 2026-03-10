"""Unit tests for smtp_outbound.dkim_signer — pure functions + DB-based keys.

Tests:
- DkimSigner._split_message(): CRLFCRLF, LFLF separators, no separator
- DkimSigner._canonicalize_body_relaxed(): WSP reduction, trailing WSP,
  trailing empty lines, CRLF ending
- DkimSigner._parse_headers(): normal headers, continuation lines
- DkimSigner._canonicalize_header_line_relaxed(): lowercase name, unfold,
  WSP reduction
- DkimSigner._load_db_key(): DB-based key loading + cache
- DkimSigner.invalidate_cache(): cache invalidation on rotation
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from smtp_outbound.dkim_signer import DB_KEY_CACHE_TTL, DkimSigner, _CachedKey

# =====================================================================
# DkimSigner._split_message
# =====================================================================


class TestSplitMessage:
    """Tests for DkimSigner._split_message() (static method)."""

    @pytest.mark.unit
    def test_crlf_separator(self) -> None:
        raw = b"From: a@b.com\r\nSubject: Test\r\n\r\nBody text"
        headers, body = DkimSigner._split_message(raw)
        assert headers == b"From: a@b.com\r\nSubject: Test"
        assert body == b"Body text"

    @pytest.mark.unit
    def test_lf_separator(self) -> None:
        raw = b"From: a@b.com\nSubject: Test\n\nBody text"
        headers, body = DkimSigner._split_message(raw)
        assert headers == b"From: a@b.com\nSubject: Test"
        assert body == b"Body text"

    @pytest.mark.unit
    def test_no_separator(self) -> None:
        """No blank line → all content is headers, body is empty."""
        raw = b"From: a@b.com\r\nSubject: Test"
        headers, body = DkimSigner._split_message(raw)
        assert headers == raw
        assert body == b""

    @pytest.mark.unit
    def test_empty_body(self) -> None:
        raw = b"From: a@b.com\r\n\r\n"
        headers, body = DkimSigner._split_message(raw)
        assert headers == b"From: a@b.com"
        assert body == b""

    @pytest.mark.unit
    def test_empty_message(self) -> None:
        headers, body = DkimSigner._split_message(b"")
        assert headers == b""
        assert body == b""

    @pytest.mark.unit
    def test_body_with_blank_lines(self) -> None:
        """Body may contain its own blank lines."""
        raw = b"From: a@b.com\r\n\r\nLine1\r\n\r\nLine2"
        headers, body = DkimSigner._split_message(raw)
        assert headers == b"From: a@b.com"
        assert body == b"Line1\r\n\r\nLine2"

    @pytest.mark.unit
    def test_crlf_preferred_over_lf(self) -> None:
        """If both CRLFCRLF and LFLF are present, CRLFCRLF is found first."""
        raw = b"Headers\r\n\r\nBody\n\nMore"
        headers, body = DkimSigner._split_message(raw)
        assert headers == b"Headers"
        assert body == b"Body\n\nMore"


# =====================================================================
# DkimSigner._canonicalize_body_relaxed
# =====================================================================


class TestCanonicalizeBodyRelaxed:
    """Tests for DkimSigner._canonicalize_body_relaxed() (static method)."""

    @pytest.mark.unit
    def test_wsp_reduction(self) -> None:
        """Multiple spaces/tabs reduced to single SP."""
        body = b"hello   world\t\ttest"
        result = DkimSigner._canonicalize_body_relaxed(body)
        assert b"hello world test" in result

    @pytest.mark.unit
    def test_trailing_wsp_removed(self) -> None:
        """Trailing whitespace on each line is removed."""
        body = b"hello   \r\nworld  \t\r\n"
        result = DkimSigner._canonicalize_body_relaxed(body)
        # Each line should not have trailing SP/TAB
        lines = result.decode().split("\r\n")
        for line in lines:
            if line:  # skip empty trailing
                assert not line.endswith(" ")
                assert not line.endswith("\t")

    @pytest.mark.unit
    def test_trailing_empty_lines_removed(self) -> None:
        """Empty lines at the end of the body are removed."""
        body = b"hello\r\n\r\n\r\n"
        result = DkimSigner._canonicalize_body_relaxed(body)
        assert result == b"hello\r\n"

    @pytest.mark.unit
    def test_body_ends_with_crlf(self) -> None:
        """Result must end with CRLF (RFC 6376 §3.4.4)."""
        body = b"hello"
        result = DkimSigner._canonicalize_body_relaxed(body)
        assert result.endswith(b"\r\n")

    @pytest.mark.unit
    def test_empty_body(self) -> None:
        """Empty body canonicalizes to empty bytes (no trailing CRLF)."""
        result = DkimSigner._canonicalize_body_relaxed(b"")
        assert result == b""

    @pytest.mark.unit
    def test_only_whitespace_body(self) -> None:
        """Body with only whitespace → empty after canonicalization."""
        result = DkimSigner._canonicalize_body_relaxed(b"   \r\n  \r\n")
        assert result == b""

    @pytest.mark.unit
    def test_multiline_body(self) -> None:
        body = b"line1\r\nline2\r\nline3\r\n"
        result = DkimSigner._canonicalize_body_relaxed(body)
        assert result == b"line1\r\nline2\r\nline3\r\n"

    @pytest.mark.unit
    def test_mixed_wsp_tabs_and_spaces(self) -> None:
        body = b"\t hello \t world \t\r\n"
        result = DkimSigner._canonicalize_body_relaxed(body)
        assert result == b" hello world\r\n"


# =====================================================================
# DkimSigner._parse_headers
# =====================================================================


class TestParseHeaders:
    """Tests for DkimSigner._parse_headers() (static method)."""

    @pytest.mark.unit
    def test_normal_headers(self) -> None:
        raw = b"From: sender@example.com\r\nTo: rcpt@example.com\r\nSubject: Test"
        result = DkimSigner._parse_headers(raw)
        assert len(result) == 3
        assert result[0][0] == "From"
        assert result[0][1].strip() == "sender@example.com"
        assert result[1][0] == "To"
        assert result[1][1].strip() == "rcpt@example.com"
        assert result[2][0] == "Subject"
        assert result[2][1].strip() == "Test"

    @pytest.mark.unit
    def test_continuation_lines(self) -> None:
        """Folded headers (continuation lines starting with WSP)."""
        raw = b"Subject: This is a\r\n very long subject line"
        result = DkimSigner._parse_headers(raw)
        assert len(result) == 1
        assert result[0][0] == "Subject"
        # Value should include the continuation
        assert "very long subject line" in result[0][1]

    @pytest.mark.unit
    def test_continuation_with_tab(self) -> None:
        raw = b"Subject: Part1\r\n\tPart2"
        result = DkimSigner._parse_headers(raw)
        assert len(result) == 1
        assert "Part2" in result[0][1]

    @pytest.mark.unit
    def test_empty_headers(self) -> None:
        result = DkimSigner._parse_headers(b"")
        assert result == []

    @pytest.mark.unit
    def test_header_with_empty_value(self) -> None:
        raw = b"X-Empty:"
        result = DkimSigner._parse_headers(raw)
        assert len(result) == 1
        assert result[0][0] == "X-Empty"
        assert result[0][1] == ""

    @pytest.mark.unit
    def test_multiple_colons_in_value(self) -> None:
        """Colons in the header value are not treated as name:value separators."""
        raw = b"Subject: Re: Fw: Important"
        result = DkimSigner._parse_headers(raw)
        assert len(result) == 1
        assert result[0][0] == "Subject"
        # Value includes everything after the first colon
        assert "Re: Fw: Important" in result[0][1]

    @pytest.mark.unit
    def test_lf_line_endings(self) -> None:
        """Headers with bare LF line endings (tolerant parsing)."""
        raw = b"From: a@b.com\nTo: c@d.com"
        result = DkimSigner._parse_headers(raw)
        assert len(result) == 2

    @pytest.mark.unit
    def test_mixed_line_endings(self) -> None:
        raw = b"From: a@b.com\r\nTo: c@d.com\nSubject: Mixed"
        result = DkimSigner._parse_headers(raw)
        assert len(result) == 3


# =====================================================================
# DkimSigner._canonicalize_header_line_relaxed
# =====================================================================


class TestCanonicalizeHeaderLineRelaxed:
    """Tests for DkimSigner._canonicalize_header_line_relaxed() (static method)."""

    @pytest.mark.unit
    def test_lowercase_name(self) -> None:
        result = DkimSigner._canonicalize_header_line_relaxed("From", " sender@example.com")
        assert result.startswith(b"from:")

    @pytest.mark.unit
    def test_mixed_case_name(self) -> None:
        result = DkimSigner._canonicalize_header_line_relaxed("Content-Type", " text/plain")
        assert result.startswith(b"content-type:")

    @pytest.mark.unit
    def test_unfold_continuation(self) -> None:
        """CRLF followed by WSP should be unfolded (replaced with SP)."""
        result = DkimSigner._canonicalize_header_line_relaxed(
            "Subject", " This is a\r\n very long subject"
        )
        decoded = result.decode()
        assert "\r\n " not in decoded
        assert "\n " not in decoded
        assert "This is a very long subject" in decoded

    @pytest.mark.unit
    def test_wsp_reduction(self) -> None:
        """Multiple spaces/tabs reduced to single SP."""
        result = DkimSigner._canonicalize_header_line_relaxed("Subject", "   hello   world  ")
        decoded = result.decode()
        assert "hello world" in decoded

    @pytest.mark.unit
    def test_leading_trailing_wsp_stripped(self) -> None:
        """Leading/trailing WSP on the value is stripped."""
        result = DkimSigner._canonicalize_header_line_relaxed("From", "  a@b.com  ")
        decoded = result.decode()
        assert decoded == "from:a@b.com\r\n"

    @pytest.mark.unit
    def test_result_ends_with_crlf(self) -> None:
        result = DkimSigner._canonicalize_header_line_relaxed("From", " a@b.com")
        assert result.endswith(b"\r\n")

    @pytest.mark.unit
    def test_returns_bytes(self) -> None:
        result = DkimSigner._canonicalize_header_line_relaxed("From", " a@b.com")
        assert isinstance(result, bytes)

    @pytest.mark.unit
    def test_tab_handling(self) -> None:
        """Tabs are treated as WSP and reduced."""
        result = DkimSigner._canonicalize_header_line_relaxed("Subject", "\t\thello\t\tworld\t\t")
        decoded = result.decode()
        assert decoded == "subject:hello world\r\n"

    @pytest.mark.unit
    def test_bare_lf_unfold(self) -> None:
        """Bare LF followed by WSP also gets unfolded."""
        result = DkimSigner._canonicalize_header_line_relaxed("Subject", " line1\n line2")
        decoded = result.decode()
        assert "line1" in decoded
        assert "line2" in decoded
        assert "\n " not in decoded


# =====================================================================
# _CachedKey
# =====================================================================


class TestCachedKey:
    """Tests for the _CachedKey TTL cache entry."""

    @pytest.mark.unit
    def test_not_expired_within_ttl(self) -> None:
        """Freshly created cache entry is not expired."""
        key = MagicMock()
        cached = _CachedKey(key, "sel1")
        assert not cached.is_expired()

    @pytest.mark.unit
    def test_expired_after_ttl(self) -> None:
        """Cache entry is expired after TTL elapses."""
        key = MagicMock()
        cached = _CachedKey(key, "sel1")
        # Force expiration by backdating loaded_at
        cached.loaded_at -= DB_KEY_CACHE_TTL + 1
        assert cached.is_expired()


# =====================================================================
# DkimSigner — DB-based key loading
# =====================================================================


class TestDbKeyLoading:
    """Tests for DkimSigner._load_db_key() and cache invalidation."""

    @staticmethod
    def _make_config() -> MagicMock:
        """Create a mock SmtpOutboundConfig."""
        config = MagicMock()
        config.dkim_keys_dir = "/tmp/dkim-test"
        config.mail_hostname = "mail.example.com"
        return config

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_load_db_key_returns_key_and_selector(self) -> None:
        """DB key is loaded, decrypted, and returned with its selector."""
        from cryptography.fernet import Fernet
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        # Generate a real RSA key for the test
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private_pem = private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )

        fernet_key = Fernet.generate_key()
        fernet = Fernet(fernet_key)
        encrypted_pem = fernet.encrypt(private_pem).decode("utf-8")

        # Mock DB row
        mock_dkim_key = MagicMock()
        mock_dkim_key.selector = "20260305"
        mock_dkim_key.private_key_pem = encrypted_pem

        # Mock session
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_dkim_key

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        mock_factory = MagicMock(return_value=mock_session)

        config = self._make_config()
        signer = DkimSigner(config, session_factory=mock_factory)
        signer._fernet = fernet

        result_key, result_selector = await signer._load_db_key("example.com")

        assert result_key is not None
        assert result_selector == "20260305"
        # Should be cached
        assert "example.com" in signer._db_key_cache

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_load_db_key_cache_hit(self) -> None:
        """Cached key is returned without DB query."""
        config = self._make_config()
        signer = DkimSigner(config, session_factory=MagicMock())

        mock_private_key = MagicMock()
        cached = _CachedKey(mock_private_key, "cached-sel")
        signer._db_key_cache["example.com"] = cached

        result_key, result_selector = await signer._load_db_key("example.com")

        assert result_key is mock_private_key
        assert result_selector == "cached-sel"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_load_db_key_cache_expired(self) -> None:
        """Expired cache entry triggers a new DB query."""
        from cryptography.fernet import Fernet
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private_pem = private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )

        fernet_key = Fernet.generate_key()
        fernet = Fernet(fernet_key)
        encrypted_pem = fernet.encrypt(private_pem).decode("utf-8")

        mock_dkim_key = MagicMock()
        mock_dkim_key.selector = "new-sel"
        mock_dkim_key.private_key_pem = encrypted_pem

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_dkim_key

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        mock_factory = MagicMock(return_value=mock_session)

        config = self._make_config()
        signer = DkimSigner(config, session_factory=mock_factory)
        signer._fernet = fernet

        # Put an expired entry in cache
        old_cached = _CachedKey(MagicMock(), "old-sel")
        old_cached.loaded_at -= DB_KEY_CACHE_TTL + 100
        signer._db_key_cache["example.com"] = old_cached

        result_key, result_selector = await signer._load_db_key("example.com")

        assert result_key is not None
        assert result_selector == "new-sel"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_load_db_key_no_session_factory(self) -> None:
        """Returns (None, '') when session_factory is not configured."""
        config = self._make_config()
        signer = DkimSigner(config, session_factory=None)

        result_key, result_selector = await signer._load_db_key("example.com")

        assert result_key is None
        assert result_selector == ""

    @pytest.mark.unit
    def test_invalidate_cache(self) -> None:
        """invalidate_cache() removes the cached key for a domain."""
        config = self._make_config()
        signer = DkimSigner(config)

        mock_key = MagicMock()
        signer._db_key_cache["example.com"] = _CachedKey(mock_key, "sel1")
        assert "example.com" in signer._db_key_cache

        signer.invalidate_cache("example.com")

        assert "example.com" not in signer._db_key_cache

    @pytest.mark.unit
    def test_invalidate_cache_nonexistent_domain(self) -> None:
        """invalidate_cache() is a no-op for a domain not in cache."""
        config = self._make_config()
        signer = DkimSigner(config)

        # Should not raise
        signer.invalidate_cache("nonexistent.com")
