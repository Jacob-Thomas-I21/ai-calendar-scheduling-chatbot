"""
Auth module — Google OAuth 2.0 routes and token management.

Handles the full OAuth lifecycle:
    1. Redirect user to Google consent screen
    2. Handle callback with authorization code
    3. Exchange code for tokens
    4. Encrypt tokens (Fernet) and store in SQLite
    5. Auto-refresh expired access tokens

All tokens are encrypted at rest — never stored in plaintext.
"""

import json
import secrets
from datetime import datetime, timezone

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Request, Response, HTTPException
from fastapi.responses import RedirectResponse
from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request as GoogleAuthRequest

from app.config import get_settings
from app.database import store_session_tokens, get_session_tokens, delete_session
from app.utils import get_logger, AuthenticationError

logger = get_logger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])

# Session cookie name
SESSION_COOKIE = "calendar_bot_session"


def _get_fernet() -> Fernet:
    """Get Fernet cipher instance for token encryption/decryption."""
    settings = get_settings()
    return Fernet(settings.encryption_key.encode())


def _build_oauth_flow() -> Flow:
    """
    Build Google OAuth 2.0 flow from environment config.

    Uses client config dict instead of downloaded JSON file —
    credentials are sourced from environment variables, not files.
    """
    settings = get_settings()
    client_config = {
        "web": {
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [settings.google_redirect_uri],
        }
    }
    flow = Flow.from_client_config(
        client_config,
        scopes=settings.google_scopes,
        redirect_uri=settings.google_redirect_uri,
    )
    return flow


def encrypt_tokens(tokens: dict) -> str:
    """Encrypt OAuth tokens with Fernet symmetric encryption."""
    fernet = _get_fernet()
    token_json = json.dumps(tokens).encode()
    return fernet.encrypt(token_json).decode()


def decrypt_tokens(encrypted: str) -> dict:
    """
    Decrypt OAuth tokens.

    Raises:
        AuthenticationError: If decryption fails (corrupted or wrong key)
    """
    fernet = _get_fernet()
    try:
        token_json = fernet.decrypt(encrypted.encode())
        return json.loads(token_json)
    except InvalidToken:
        raise AuthenticationError(
            "Failed to decrypt tokens — encryption key may have changed",
            detail="Token decryption failed",
        )


async def get_valid_credentials(session_id: str) -> Credentials:
    """
    Get valid Google OAuth credentials for a session.

    Handles auto-refresh of expired access tokens. Updates stored tokens
    if a refresh occurs.

    Args:
        session_id: Session to get credentials for

    Returns:
        Valid Google OAuth Credentials object

    Raises:
        AuthenticationError: If no tokens exist or refresh fails
    """
    encrypted = await get_session_tokens(session_id)
    if not encrypted:
        raise AuthenticationError(
            "No calendar connected. Please connect your Google Calendar first.",
            detail="No tokens found for session",
        )

    token_data = decrypt_tokens(encrypted)

    credentials = Credentials(
        token=token_data.get("token"),
        refresh_token=token_data.get("refresh_token"),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=get_settings().google_client_id,
        client_secret=get_settings().google_client_secret,
        scopes=get_settings().google_scopes,
    )

    # Auto-refresh if expired
    if credentials.expired and credentials.refresh_token:
        try:
            credentials.refresh(GoogleAuthRequest())
            logger.info("tokens_refreshed", session_id=session_id)

            # Update stored tokens with new access token
            updated_tokens = {
                "token": credentials.token,
                "refresh_token": credentials.refresh_token,
                "expiry": credentials.expiry.isoformat() if credentials.expiry else None,
            }
            await store_session_tokens(session_id, encrypt_tokens(updated_tokens))
        except Exception as e:
            logger.error("token_refresh_failed", session_id=session_id, error=str(e))
            raise AuthenticationError(
                "Your calendar connection has expired. Please reconnect.",
                detail=f"Token refresh failed: {e}",
            )

    if not credentials.valid:
        raise AuthenticationError(
            "Your calendar connection is invalid. Please reconnect.",
            detail="Credentials not valid after refresh attempt",
        )

    return credentials


def _get_session_id(request: Request) -> str | None:
    """Extract session ID from cookie."""
    return request.cookies.get(SESSION_COOKIE)


# =============================================================================
# Routes
# =============================================================================


@router.get("/google/login")
async def google_login():
    """
    Initiate Google OAuth 2.0 login flow.

    Redirects the user to Google's consent screen where they grant
    calendar access permissions.
    """
    flow = _build_oauth_flow()

    authorization_url, state = flow.authorization_url(
        access_type="offline",  # Request refresh token
        include_granted_scopes="true",
        prompt="consent",  # Force consent to get refresh token
    )

    logger.info("oauth_login_initiated", state=state)

    response = RedirectResponse(url=authorization_url)
    # Store state in cookie for CSRF protection
    response.set_cookie(
        key="oauth_state",
        value=state,
        httponly=True,
        samesite="lax",
        max_age=600,  # 10 minutes
    )
    return response


@router.get("/google/callback")
async def google_callback(request: Request, code: str, state: str):
    """
    Handle Google OAuth 2.0 callback.

    Exchanges the authorization code for access + refresh tokens,
    encrypts them, and stores them in SQLite.
    """
    # Verify state for CSRF protection
    stored_state = request.cookies.get("oauth_state")
    if not stored_state or stored_state != state:
        logger.warning("oauth_state_mismatch", expected=stored_state, received=state)
        raise HTTPException(status_code=400, detail="Invalid OAuth state")

    flow = _build_oauth_flow()

    try:
        flow.fetch_token(code=code)
    except Exception as e:
        logger.error("oauth_token_exchange_failed", error=str(e))
        raise HTTPException(status_code=400, detail=f"Failed to exchange code: {e}")

    credentials = flow.credentials

    # Build token data for storage
    token_data = {
        "token": credentials.token,
        "refresh_token": credentials.refresh_token,
        "expiry": credentials.expiry.isoformat() if credentials.expiry else None,
    }

    # Generate session ID and store encrypted tokens
    session_id = secrets.token_urlsafe(32)
    encrypted = encrypt_tokens(token_data)
    await store_session_tokens(session_id, encrypted)

    logger.info("oauth_callback_success", session_id=session_id)

    # Redirect back to frontend with session cookie
    settings = get_settings()
    frontend_url = settings.cors_origin_list[0] if settings.cors_origin_list else "http://localhost:5173"
    response = RedirectResponse(url=f"{frontend_url}?auth=success")

    response.set_cookie(
        key=SESSION_COOKIE,
        value=session_id,
        httponly=True,
        samesite="lax",
        max_age=86400 * 30,  # 30 days
    )
    # Clear OAuth state cookie
    response.delete_cookie(key="oauth_state")

    return response


@router.get("/status")
async def auth_status(request: Request):
    """
    Check if the current session has a valid calendar connection.

    Returns:
        {"authenticated": true/false, "session_id": "..."}
    """
    session_id = _get_session_id(request)
    if not session_id:
        return {"authenticated": False, "session_id": None}

    try:
        encrypted = await get_session_tokens(session_id)
        if not encrypted:
            return {"authenticated": False, "session_id": session_id}

        # Try to build credentials — don't fully validate (saves an API call)
        decrypt_tokens(encrypted)
        return {"authenticated": True, "session_id": session_id}

    except AuthenticationError:
        return {"authenticated": False, "session_id": session_id}


@router.post("/logout")
async def logout(request: Request):
    """
    Disconnect Google Calendar and clear session.

    Deletes stored tokens and clears the session cookie.
    """
    session_id = _get_session_id(request)
    if session_id:
        await delete_session(session_id)
        logger.info("user_logged_out", session_id=session_id)

    response = Response(
        content='{"message": "Logged out successfully"}',
        media_type="application/json",
    )
    response.delete_cookie(key=SESSION_COOKIE)
    return response
