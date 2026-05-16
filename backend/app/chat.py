"""
WebSocket Chat endpoint — real-time messaging between frontend and AI agent.

Handles:
    - WebSocket connection lifecycle (connect, receive, send, disconnect)
    - Message routing to the AI agent
    - Structured response types (text, slots, confirmation, error, auth_required)
    - Session validation from cookies
"""

import json
import traceback

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query
from starlette.websockets import WebSocketState

from app.auth import get_valid_credentials, SESSION_COOKIE
from app.agent import CalendarAgent
from app.utils import get_logger, AuthenticationError

logger = get_logger(__name__)
router = APIRouter()


async def _send_json(ws: WebSocket, data: dict) -> None:
    """Send JSON data over WebSocket, safely handling closed connections."""
    if ws.client_state == WebSocketState.CONNECTED:
        await ws.send_json(data)


@router.websocket("/ws/chat/{session_id}")
async def websocket_chat(websocket: WebSocket, session_id: str):
    """
    WebSocket endpoint for real-time chat with the calendar agent.

    Message Format (Client → Server):
        {"type": "message", "content": "Book a meeting tomorrow"}

    Response Format (Server → Client):
        {"type": "text|slots|confirmation|error|auth_required", "message": "...", "data": {...}}

    Args:
        session_id: Session ID for auth and conversation context
    """
    await websocket.accept()
    logger.info("websocket_connected", session_id=session_id)

    # Send welcome message
    await _send_json(websocket, {
        "type": "text",
        "message": (
            "👋 Hi! I'm your calendar scheduling assistant. "
            "I can help you find available time slots and book appointments on your Google Calendar.\n\n"
            "What would you like to schedule?"
        ),
        "data": None,
    })

    try:
        while True:
            # Receive message from client
            raw_data = await websocket.receive_text()

            try:
                data = json.loads(raw_data)
            except json.JSONDecodeError:
                await _send_json(websocket, {
                    "type": "error",
                    "message": "Invalid message format.",
                    "data": None,
                })
                continue

            user_message = data.get("content", "").strip()
            if not user_message:
                continue

            logger.info(
                "message_received",
                session_id=session_id,
                content_length=len(user_message),
            )

            # Send typing indicator
            await _send_json(websocket, {
                "type": "typing",
                "message": None,
                "data": None,
            })

            # Validate authentication
            try:
                credentials = await get_valid_credentials(session_id)
            except AuthenticationError as e:
                logger.warning(
                    "auth_required",
                    session_id=session_id,
                    reason=e.message,
                )
                await _send_json(websocket, {
                    "type": "auth_required",
                    "message": e.message,
                    "data": None,
                })
                continue

            # Process message through AI agent
            try:
                agent = CalendarAgent(
                    session_id=session_id,
                    credentials=credentials,
                )
                response = await agent.process_message(user_message)

                # Build response payload
                response_payload = {
                    "type": response.get("type", "text"),
                    "message": response.get("message", ""),
                    "data": {},
                }

                # Include structured data based on type
                if response.get("slots"):
                    response_payload["data"]["slots"] = response["slots"]

                if response.get("event"):
                    response_payload["data"]["event"] = response["event"]

                await _send_json(websocket, response_payload)

                logger.info(
                    "response_sent",
                    session_id=session_id,
                    type=response_payload["type"],
                )

            except Exception as e:
                logger.error(
                    "agent_processing_error",
                    session_id=session_id,
                    error=str(e),
                    traceback=traceback.format_exc(),
                )
                await _send_json(websocket, {
                    "type": "error",
                    "message": (
                        "I encountered an unexpected error processing your request. "
                        "Please try again."
                    ),
                    "data": None,
                })

    except WebSocketDisconnect:
        logger.info("websocket_disconnected", session_id=session_id)

    except Exception as e:
        logger.error(
            "websocket_error",
            session_id=session_id,
            error=str(e),
            traceback=traceback.format_exc(),
        )
        try:
            await _send_json(websocket, {
                "type": "error",
                "message": "Connection error. Please refresh the page.",
                "data": None,
            })
        except Exception:
            pass
