"""
Conversation module — session-scoped chat history with SQLite persistence.

Manages the OpenAI message format (role/content/tool_calls) and handles
history trimming to stay within token limits.
"""

from app.database import save_message, get_conversation_history, clear_conversation
from app.utils import get_logger

logger = get_logger(__name__)

# Maximum messages to keep in context window (prevents token overflow)
MAX_CONTEXT_MESSAGES = 40


class ConversationManager:
    """
    Manages conversation history for a single session.

    Handles:
        - Adding user/assistant/tool messages
        - Retrieving history in OpenAI message format
        - Trimming old messages to stay within token limits
        - Persisting to SQLite for multi-turn support across reconnects
    """

    def __init__(self, session_id: str):
        self.session_id = session_id

    async def add_user_message(self, content: str) -> None:
        """Record a user message."""
        await save_message(self.session_id, "user", content)
        logger.debug("message_saved", session_id=self.session_id, role="user")

    async def add_assistant_message(
        self, content: str, tool_calls: list[dict] | None = None
    ) -> None:
        """Record an assistant message, optionally with tool calls."""
        await save_message(
            self.session_id, "assistant", content, tool_calls=tool_calls
        )
        logger.debug("message_saved", session_id=self.session_id, role="assistant")

    async def add_tool_result(self, tool_call_id: str, content: str) -> None:
        """Record a tool execution result."""
        await save_message(
            self.session_id, "tool", content, tool_call_id=tool_call_id
        )
        logger.debug(
            "message_saved",
            session_id=self.session_id,
            role="tool",
            tool_call_id=tool_call_id,
        )

    async def get_messages(self) -> list[dict]:
        """
        Get conversation history in OpenAI message format.

        Returns the most recent MAX_CONTEXT_MESSAGES messages,
        formatted for the OpenAI Chat Completions API.
        """
        raw_messages = await get_conversation_history(
            self.session_id, limit=MAX_CONTEXT_MESSAGES
        )

        # Convert to OpenAI format
        formatted = []
        for msg in raw_messages:
            entry: dict = {"role": msg["role"], "content": msg["content"]}

            if msg.get("tool_call_id"):
                entry["tool_call_id"] = msg["tool_call_id"]

            if msg.get("tool_calls"):
                entry["tool_calls"] = msg["tool_calls"]
                # OpenAI requires content to be None when tool_calls are present
                if not entry["content"]:
                    entry["content"] = None

            formatted.append(entry)

        return formatted

    async def clear(self) -> None:
        """Clear all conversation history for this session."""
        await clear_conversation(self.session_id)
        logger.info("conversation_cleared", session_id=self.session_id)
