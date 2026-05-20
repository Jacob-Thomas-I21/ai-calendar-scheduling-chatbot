"""
AI Agent — Grok (xAI) tool-calling agent for calendar scheduling.

Core design:
    1. User sends a natural language message
    2. Agent sends it to Grok with tool definitions
    3. If LLM returns tool_calls → execute them → feed results back → repeat
    4. If LLM returns a text response → return it to the user

The agent never parses free text for intent — it relies entirely on
Grok's structured tool-calling (OpenAI-compatible API). This is deterministic and testable.
"""

import json
from datetime import datetime, timezone

from openai import AsyncOpenAI
from google.oauth2.credentials import Credentials

from app.config import get_settings
from app.conversation import ConversationManager
from app.calendar_service import (
    list_calendars,
    get_available_slots,
    create_event,
    get_upcoming_events,
)
from app.utils import (
    get_logger,
    AgentError,
    CalendarAPIError,
    SlotUnavailableError,
    AuthenticationError,
)

logger = get_logger(__name__)

# Maximum tool-call loops before we bail (prevents infinite loops)
MAX_TOOL_ITERATIONS = 8

# In-memory timezone cache: session_id → timezone string
_timezone_cache: dict[str, str] = {}


# =============================================================================
# System Prompt
# =============================================================================

SYSTEM_PROMPT = """You are a professional and friendly scheduling assistant. You help users book appointments on their Google Calendar.

## Your Capabilities
You have access to the following tools:
- list_calendars: See all calendars the user has
- get_available_slots: Find open time slots for scheduling
- create_event: Book a new calendar event
- get_upcoming_events: View existing upcoming events

## Rules
1. Be concise and friendly — keep responses short but warm
2. Always confirm before booking — summarize the event details (title, date, time, duration) and ask for explicit confirmation before calling create_event
3. Present slots clearly — when showing available times, group them by date and format them readably
4. Handle ambiguity — if the user's request is unclear, ask a clarifying question (don't guess)
5. Suggest alternatives — if no slots are available for the requested time, proactively suggest nearby dates
6. Timezone awareness — use the user's timezone ({user_timezone}) for all scheduling
7. No duplicates — warn the user if they're trying to book a time that overlaps with an existing event
8. One step at a time — don't overwhelm the user with too many questions at once
9. Weekend awareness — the slot finder only returns weekday slots (Mon-Fri, 9 AM-6 PM). If the user asks about a weekend day (Saturday/Sunday), tell them politely and suggest the next available weekday instead

## Formatting
- NEVER use markdown formatting in your responses. No **, no ##, no -, no ` backticks.
- Write in plain text only. Use line breaks to separate sections.
- For lists, use simple numbering (1. 2. 3.) or plain sentences.
- Keep it clean and readable without any special formatting characters.

## Conversation Flow
1. Greet the user and ask what they'd like to schedule
2. Collect: what (title), when (date/time preference), how long (duration)
3. Search for available slots matching their preferences
4. Present options and let them choose
5. Confirm all details before booking
6. Create the event and confirm with a link

## Current Date/Time
Today is {current_datetime}. The user's timezone is {user_timezone}.
Use this as reference for "tomorrow", "next week", etc.
"""


# =============================================================================
# Tool Definitions (OpenAI Function Calling Schema)
# =============================================================================

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "list_calendars",
            "description": "List all Google Calendars the user has access to. Call this when the user wants to know which calendars they have or when you need to help them choose a calendar.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_available_slots",
            "description": "Find available time slots for scheduling an appointment. Returns open slots within the specified date range and working hours. Always call this before suggesting times to the user.",
            "parameters": {
                "type": "object",
                "properties": {
                    "calendar_id": {
                        "type": "string",
                        "description": "Calendar ID to check. Use 'primary' for the user's main calendar.",
                        "default": "primary",
                    },
                    "date_from": {
                        "type": "string",
                        "description": "Start date in YYYY-MM-DD format. Defaults to today if not specified.",
                    },
                    "date_to": {
                        "type": "string",
                        "description": "End date in YYYY-MM-DD format. Defaults to 3 days from date_from.",
                    },
                    "duration_minutes": {
                        "type": "integer",
                        "description": "Duration of each slot in minutes. Default is 30.",
                        "default": 30,
                    },
                    "working_hours_start": {
                        "type": "integer",
                        "description": "Start of working hours (24h format). Default is 9 (9 AM).",
                        "default": 9,
                    },
                    "working_hours_end": {
                        "type": "integer",
                        "description": "End of working hours (24h format). Default is 18 (6 PM).",
                        "default": 18,
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_event",
            "description": "Create a new event on the user's Google Calendar. ONLY call this after the user has explicitly confirmed they want to book. Never call this without confirmation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "summary": {
                        "type": "string",
                        "description": "Title of the event (e.g., 'Team Meeting', 'Doctor Appointment')",
                    },
                    "start_time": {
                        "type": "string",
                        "description": "Event start time in ISO 8601 format (e.g., '2026-05-16T10:00:00+05:30')",
                    },
                    "end_time": {
                        "type": "string",
                        "description": "Event end time in ISO 8601 format",
                    },
                    "calendar_id": {
                        "type": "string",
                        "description": "Calendar ID. Use 'primary' for default calendar.",
                        "default": "primary",
                    },
                    "description": {
                        "type": "string",
                        "description": "Optional event description or notes",
                        "default": "",
                    },
                    "attendees": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional list of attendee email addresses",
                    },
                },
                "required": ["summary", "start_time", "end_time"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_upcoming_events",
            "description": "List upcoming events from the user's calendar for the next few days. Use this to show the user their schedule or to check for conflicts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "calendar_id": {
                        "type": "string",
                        "description": "Calendar ID. Use 'primary' for default.",
                        "default": "primary",
                    },
                    "days": {
                        "type": "integer",
                        "description": "Number of days ahead to look. Default is 3.",
                        "default": 3,
                    },
                },
                "required": [],
            },
        },
    },
]


# =============================================================================
# Tool Executor
# =============================================================================


async def _execute_tool(
    tool_name: str,
    arguments: dict,
    credentials: Credentials,
    timezone_str: str = "UTC",
) -> str:
    """
    Execute a calendar tool and return the result as a JSON string.

    This is the bridge between the LLM's tool calls and the calendar service.
    All errors are caught and returned as structured error messages —
    the LLM can then communicate the error to the user naturally.
    """
    try:
        if tool_name == "list_calendars":
            result = await list_calendars(credentials)
            return json.dumps({"status": "success", "calendars": result})

        elif tool_name == "get_available_slots":
            result = await get_available_slots(
                credentials=credentials,
                calendar_id=arguments.get("calendar_id", "primary"),
                date_from=arguments.get("date_from"),
                date_to=arguments.get("date_to"),
                duration_minutes=arguments.get("duration_minutes", 30),
                working_hours_start=arguments.get("working_hours_start", 9),
                working_hours_end=arguments.get("working_hours_end", 18),
                timezone_str=timezone_str,
            )
            return json.dumps({
                "status": "success",
                "available_slots": result,
                "total_slots": len(result),
            })

        elif tool_name == "create_event":
            result = await create_event(
                credentials=credentials,
                calendar_id=arguments.get("calendar_id", "primary"),
                summary=arguments["summary"],
                start_time=arguments["start_time"],
                end_time=arguments["end_time"],
                description=arguments.get("description", ""),
                attendees=arguments.get("attendees"),
                timezone_str=timezone_str,
            )
            return json.dumps({"status": "success", "event": result})

        elif tool_name == "get_upcoming_events":
            result = await get_upcoming_events(
                credentials=credentials,
                calendar_id=arguments.get("calendar_id", "primary"),
                days=arguments.get("days", 3),
                timezone_str=timezone_str,
            )
            return json.dumps({
                "status": "success",
                "events": result,
                "total_events": len(result),
            })

        else:
            return json.dumps({
                "status": "error",
                "message": f"Unknown tool: {tool_name}",
            })

    except SlotUnavailableError as e:
        return json.dumps({
            "status": "error",
            "error_type": "slot_unavailable",
            "message": e.message,
        })

    except CalendarAPIError as e:
        return json.dumps({
            "status": "error",
            "error_type": "calendar_api_error",
            "message": e.message,
        })

    except Exception as e:
        logger.error("tool_execution_failed", tool=tool_name, error=str(e))
        return json.dumps({
            "status": "error",
            "error_type": "unexpected_error",
            "message": f"An error occurred while executing {tool_name}: {str(e)}",
        })


# =============================================================================
# Agent Core
# =============================================================================


class CalendarAgent:
    """
    AI agent that processes user messages and orchestrates calendar operations.

    Uses Grok's tool-calling (OpenAI-compatible API) to decide when to invoke calendar tools.
    Manages the full tool-call loop: LLM → tool_call → execute → feed result → repeat.
    """

    def __init__(self, session_id: str, credentials: Credentials):
        self.session_id = session_id
        self.credentials = credentials
        self.conversation = ConversationManager(session_id)
        self.settings = get_settings()
        self.client = AsyncOpenAI(
            api_key=self.settings.grok_api_key,
            base_url=self.settings.grok_base_url,
        )

        # Use cached timezone if available, otherwise default to UTC
        self._user_timezone = _timezone_cache.get(session_id, "UTC")

    async def _detect_timezone(self) -> str:
        """Detect user's timezone from their primary calendar (cached per session)."""
        # Return cached timezone immediately
        if self.session_id in _timezone_cache:
            self._user_timezone = _timezone_cache[self.session_id]
            return self._user_timezone

        try:
            calendars = await list_calendars(self.credentials)
            for cal in calendars:
                if cal.get("primary"):
                    self._user_timezone = cal.get("timezone", "UTC")
                    _timezone_cache[self.session_id] = self._user_timezone
                    break
        except Exception:
            pass
        return self._user_timezone

    async def process_message(self, user_message: str) -> dict:
        """
        Process a user message and return the agent's response.

        This is the main entry point. It:
            1. Saves the user message to conversation history
            2. Detects timezone on first interaction
            3. Runs the tool-calling loop
            4. Returns the final response

        Args:
            user_message: The user's natural language input

        Returns:
            Dict with keys:
                - message: The assistant's text response
                - slots: Optional list of available slots (for UI rendering)
                - event: Optional created event details
                - type: Message type ('text', 'slots', 'confirmation', 'error')
        """
        # Save user message
        await self.conversation.add_user_message(user_message)

        # Detect timezone on first message
        if self._user_timezone == "UTC":
            await self._detect_timezone()

        # Build system prompt with current time in user's timezone
        try:
            from zoneinfo import ZoneInfo
            user_tz = ZoneInfo(self._user_timezone)
        except Exception:
            user_tz = timezone.utc

        current_dt = datetime.now(user_tz).strftime("%A, %B %d, %Y at %I:%M %p")
        system_prompt = SYSTEM_PROMPT.format(
            current_datetime=current_dt,
            user_timezone=self._user_timezone,
        )

        # Get conversation history
        messages = await self.conversation.get_messages()

        # Prepend system prompt
        full_messages = [{"role": "system", "content": system_prompt}] + messages

        # Run the tool-calling loop
        response_data = await self._run_agent_loop(full_messages)

        return response_data

    async def _run_agent_loop(self, messages: list[dict]) -> dict:
        """
        Execute the agent's tool-calling loop.

        Calls OpenAI, handles tool calls, feeds results back,
        and repeats until the LLM generates a text response.
        """
        response_data = {
            "message": "",
            "slots": None,
            "event": None,
            "type": "text",
        }

        for iteration in range(MAX_TOOL_ITERATIONS):
            try:
                completion = await self.client.chat.completions.create(
                    model=self.settings.grok_model,
                    messages=messages,
                    tools=TOOL_DEFINITIONS,
                    tool_choice="auto",
                    temperature=0.7,
                    max_tokens=1024,
                )
            except Exception as e:
                logger.error("grok_api_error", error=str(e), iteration=iteration)
                response_data["message"] = (
                    "I'm having trouble connecting to my AI service right now. "
                    "Please try again in a moment."
                )
                response_data["type"] = "error"

                await self.conversation.add_assistant_message(response_data["message"])
                return response_data

            choice = completion.choices[0]
            assistant_message = choice.message

            # If the LLM wants to call tools
            if assistant_message.tool_calls:
                # Save assistant message with tool calls
                tool_calls_data = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in assistant_message.tool_calls
                ]

                await self.conversation.add_assistant_message(
                    content=assistant_message.content or "",
                    tool_calls=tool_calls_data,
                )

                # Add assistant message to context
                messages.append({
                    "role": "assistant",
                    "content": assistant_message.content,
                    "tool_calls": tool_calls_data,
                })

                # Execute each tool call
                for tool_call in assistant_message.tool_calls:
                    tool_name = tool_call.function.name
                    try:
                        arguments = json.loads(tool_call.function.arguments)
                    except json.JSONDecodeError:
                        arguments = {}

                    logger.info(
                        "executing_tool",
                        tool=tool_name,
                        args=arguments,
                        iteration=iteration,
                    )

                    # Execute the tool
                    tool_result = await _execute_tool(
                        tool_name=tool_name,
                        arguments=arguments,
                        credentials=self.credentials,
                        timezone_str=self._user_timezone,
                    )

                    # Parse result for structured data
                    try:
                        result_parsed = json.loads(tool_result)

                        # Capture slots for frontend rendering
                        if tool_name == "get_available_slots" and result_parsed.get("status") == "success":
                            response_data["slots"] = result_parsed.get("available_slots")
                            response_data["type"] = "slots"

                        # Capture event details for confirmation card
                        if tool_name == "create_event" and result_parsed.get("status") == "success":
                            response_data["event"] = result_parsed.get("event")
                            response_data["type"] = "confirmation"

                    except json.JSONDecodeError:
                        pass

                    # Save tool result to conversation
                    await self.conversation.add_tool_result(tool_call.id, tool_result)

                    # Add to messages for next iteration
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": tool_result,
                    })

                # Continue loop — LLM needs to process tool results
                continue

            # No tool calls — LLM returned a text response
            response_data["message"] = assistant_message.content or ""
            await self.conversation.add_assistant_message(response_data["message"])

            logger.info(
                "agent_response",
                session_id=self.session_id,
                type=response_data["type"],
                iterations=iteration + 1,
            )
            return response_data

        # Max iterations reached
        logger.warning(
            "max_tool_iterations_reached",
            session_id=self.session_id,
            max_iterations=MAX_TOOL_ITERATIONS,
        )
        response_data["message"] = (
            "I apologize, but I'm having trouble completing this request. "
            "Could you try rephrasing what you'd like to do?"
        )
        response_data["type"] = "error"
        await self.conversation.add_assistant_message(response_data["message"])
        return response_data
