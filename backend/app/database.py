"""
Database module — SQLite schema and async connection management.

Tables:
    - sessions: Maps session IDs to encrypted OAuth tokens
    - conversations: Stores chat history for multi-turn context

Uses aiosqlite for async SQLite access. Schema is auto-created on startup.
"""

import aiosqlite
import json
from pathlib import Path
from datetime import datetime, timezone

from app.utils import get_logger

logger = get_logger(__name__)

# Database file path (relative to where uvicorn is run)
DB_PATH = Path("calendar_bot.db")


async def init_database() -> None:
    """
    Initialize the SQLite database with required tables.

    Called once at application startup. Safe to call multiple times
    (uses IF NOT EXISTS).
    """
    async with aiosqlite.connect(DB_PATH) as db:
        # Sessions table — stores encrypted OAuth tokens per session
        await db.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                encrypted_tokens TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        # Conversations table — stores chat history per session
        await db.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system', 'tool')),
                content TEXT NOT NULL,
                tool_call_id TEXT,
                tool_calls TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id)
            )
        """)

        # Index for fast conversation retrieval by session
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_conversations_session
            ON conversations(session_id, created_at)
        """)

        await db.commit()

    logger.info("database_initialized", path=str(DB_PATH))


def _now_iso() -> str:
    """Current UTC timestamp in ISO format."""
    return datetime.now(timezone.utc).isoformat()


# =============================================================================
# Session / Token Operations
# =============================================================================


async def store_session_tokens(session_id: str, encrypted_tokens: str) -> None:
    """
    Store or update encrypted OAuth tokens for a session.

    Args:
        session_id: Unique session identifier
        encrypted_tokens: Fernet-encrypted token JSON string
    """
    now = _now_iso()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT INTO sessions (session_id, encrypted_tokens, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                encrypted_tokens = excluded.encrypted_tokens,
                updated_at = excluded.updated_at
            """,
            (session_id, encrypted_tokens, now, now),
        )
        await db.commit()

    logger.info("session_tokens_stored", session_id=session_id)


async def get_session_tokens(session_id: str) -> str | None:
    """
    Retrieve encrypted OAuth tokens for a session.

    Returns:
        Encrypted token string, or None if session doesn't exist.
    """
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT encrypted_tokens FROM sessions WHERE session_id = ?",
            (session_id,),
        )
        row = await cursor.fetchone()
        return row[0] if row else None


async def delete_session(session_id: str) -> None:
    """Delete a session and all its conversation history."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM conversations WHERE session_id = ?", (session_id,))
        await db.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
        await db.commit()

    logger.info("session_deleted", session_id=session_id)


# =============================================================================
# Conversation History Operations
# =============================================================================


async def save_message(
    session_id: str,
    role: str,
    content: str,
    tool_call_id: str | None = None,
    tool_calls: list[dict] | None = None,
) -> None:
    """
    Save a single message to conversation history.

    Args:
        session_id: Session this message belongs to
        role: One of 'user', 'assistant', 'system', 'tool'
        content: Message content
        tool_call_id: ID of the tool call this message responds to (for role='tool')
        tool_calls: List of tool calls made by the assistant
    """
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT INTO conversations (session_id, role, content, tool_call_id, tool_calls, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                role,
                content,
                tool_call_id,
                json.dumps(tool_calls) if tool_calls else None,
                _now_iso(),
            ),
        )
        await db.commit()


async def get_conversation_history(
    session_id: str, limit: int = 50
) -> list[dict]:
    """
    Retrieve conversation history for a session.

    Returns the most recent `limit` messages, ordered chronologically.
    Each message is a dict with keys: role, content, tool_call_id, tool_calls.

    Args:
        session_id: Session to retrieve history for
        limit: Maximum number of messages to return (most recent)
    """
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT role, content, tool_call_id, tool_calls
            FROM conversations
            WHERE session_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (session_id, limit),
        )
        rows = await cursor.fetchall()

    # Reverse to get chronological order (we fetched DESC for LIMIT)
    messages = []
    for role, content, tool_call_id, tool_calls_json in reversed(rows):
        msg: dict = {"role": role, "content": content}
        if tool_call_id:
            msg["tool_call_id"] = tool_call_id
        if tool_calls_json:
            msg["tool_calls"] = json.loads(tool_calls_json)
        messages.append(msg)

    return messages


async def clear_conversation(session_id: str) -> None:
    """Clear all conversation history for a session."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM conversations WHERE session_id = ?", (session_id,))
        await db.commit()

    logger.info("conversation_cleared", session_id=session_id)
