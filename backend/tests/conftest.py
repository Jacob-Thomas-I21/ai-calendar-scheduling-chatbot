"""Shared test fixtures for the AI Calendar Chatbot test suite."""

import pytest
import json
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo


@pytest.fixture
def mock_credentials():
    """Mock Google OAuth credentials."""
    creds = MagicMock()
    creds.valid = True
    creds.expired = False
    creds.token = "mock-access-token"
    creds.refresh_token = "mock-refresh-token"
    return creds


@pytest.fixture
def mock_calendar_service():
    """Mock Google Calendar API service."""
    service = MagicMock()

    # Mock calendarList().list().execute()
    service.calendarList.return_value.list.return_value.execute.return_value = {
        "items": [
            {
                "id": "primary",
                "summary": "Test Calendar",
                "primary": True,
                "timeZone": "Asia/Kolkata",
            },
            {
                "id": "work@group.calendar.google.com",
                "summary": "Work Calendar",
                "primary": False,
                "timeZone": "Asia/Kolkata",
            },
        ]
    }

    return service


@pytest.fixture
def mock_freebusy_empty():
    """Mock FreeBusy response with no busy periods (fully available)."""
    return {
        "calendars": {
            "primary": {
                "busy": []
            }
        }
    }


@pytest.fixture
def mock_freebusy_busy():
    """Mock FreeBusy response with some busy periods."""
    tz = ZoneInfo("Asia/Kolkata")
    tomorrow = datetime.now(tz).date() + timedelta(days=1)

    return {
        "calendars": {
            "primary": {
                "busy": [
                    {
                        "start": datetime.combine(tomorrow, datetime.min.time().replace(hour=10), tzinfo=tz).isoformat(),
                        "end": datetime.combine(tomorrow, datetime.min.time().replace(hour=11), tzinfo=tz).isoformat(),
                    },
                    {
                        "start": datetime.combine(tomorrow, datetime.min.time().replace(hour=14), tzinfo=tz).isoformat(),
                        "end": datetime.combine(tomorrow, datetime.min.time().replace(hour=15, minute=30), tzinfo=tz).isoformat(),
                    },
                ]
            }
        }
    }


@pytest.fixture
def mock_created_event():
    """Mock event creation response."""
    return {
        "id": "event123",
        "summary": "Test Meeting",
        "start": {"dateTime": "2026-05-16T10:00:00+05:30"},
        "end": {"dateTime": "2026-05-16T10:30:00+05:30"},
        "htmlLink": "https://calendar.google.com/event?id=event123",
    }


@pytest.fixture
def sample_openai_text_response():
    """Mock OpenAI response with plain text (no tool calls)."""
    response = MagicMock()
    choice = MagicMock()
    choice.message.content = "I'd be happy to help you schedule a meeting!"
    choice.message.tool_calls = None
    response.choices = [choice]
    return response


@pytest.fixture
def sample_openai_tool_call_response():
    """Mock OpenAI response with a tool call."""
    response = MagicMock()
    choice = MagicMock()
    choice.message.content = None

    tool_call = MagicMock()
    tool_call.id = "call_abc123"
    tool_call.function.name = "get_available_slots"
    tool_call.function.arguments = json.dumps({
        "calendar_id": "primary",
        "date_from": "2026-05-16",
        "duration_minutes": 30,
    })

    choice.message.tool_calls = [tool_call]
    response.choices = [choice]
    return response
