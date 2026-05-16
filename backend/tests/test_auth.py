"""Tests for the Auth module — token encryption, session management."""

import pytest
import json
from unittest.mock import patch, MagicMock, AsyncMock

from app.auth import encrypt_tokens, decrypt_tokens
from app.utils import AuthenticationError


# Use a fixed test Fernet key
TEST_FERNET_KEY = "ZmFrZS1mZXJuZXQta2V5LWZvci10ZXN0aW5nMTIzNDU="  # base64 of 32 bytes


class TestTokenEncryption:
    """Tests for Fernet token encryption/decryption."""

    @patch("app.auth.get_settings")
    def test_encrypt_decrypt_roundtrip(self, mock_settings):
        """Tokens should survive encrypt → decrypt roundtrip."""
        from cryptography.fernet import Fernet

        key = Fernet.generate_key().decode()
        mock_settings.return_value.encryption_key = key

        original_tokens = {
            "token": "ya29.access-token",
            "refresh_token": "1//refresh-token",
            "expiry": "2026-05-16T10:00:00",
        }

        encrypted = encrypt_tokens(original_tokens)
        assert encrypted != json.dumps(original_tokens)  # Should be encrypted

        decrypted = decrypt_tokens(encrypted)
        assert decrypted == original_tokens

    @patch("app.auth.get_settings")
    def test_decrypt_with_wrong_key_fails(self, mock_settings):
        """Decryption with wrong key should raise AuthenticationError."""
        from cryptography.fernet import Fernet

        # Encrypt with key A
        key_a = Fernet.generate_key().decode()
        mock_settings.return_value.encryption_key = key_a
        encrypted = encrypt_tokens({"token": "test"})

        # Try to decrypt with key B
        key_b = Fernet.generate_key().decode()
        mock_settings.return_value.encryption_key = key_b

        with pytest.raises(AuthenticationError):
            decrypt_tokens(encrypted)

    @patch("app.auth.get_settings")
    def test_encrypted_tokens_are_not_plaintext(self, mock_settings):
        """Encrypted output should not contain the original token value."""
        from cryptography.fernet import Fernet

        key = Fernet.generate_key().decode()
        mock_settings.return_value.encryption_key = key

        tokens = {"token": "super-secret-access-token"}
        encrypted = encrypt_tokens(tokens)

        assert "super-secret-access-token" not in encrypted


class TestOAuthFlow:
    """Tests for OAuth route behavior."""

    @patch("app.auth.get_settings")
    def test_build_oauth_flow(self, mock_settings):
        """OAuth flow should be buildable from env config."""
        mock_settings.return_value.google_client_id = "test-client-id"
        mock_settings.return_value.google_client_secret = "test-secret"
        mock_settings.return_value.google_redirect_uri = "http://localhost:8000/api/auth/google/callback"
        mock_settings.return_value.google_scopes = [
            "https://www.googleapis.com/auth/calendar.readonly",
            "https://www.googleapis.com/auth/calendar.events",
        ]

        from app.auth import _build_oauth_flow

        flow = _build_oauth_flow()
        assert flow is not None
        assert flow.redirect_uri == "http://localhost:8000/api/auth/google/callback"
