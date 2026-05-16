"""Tests for the AI Agent — tool-calling sequences and conversation flow."""

import pytest
import json
from unittest.mock import patch, MagicMock, AsyncMock

from app.agent import CalendarAgent, _execute_tool, TOOL_DEFINITIONS


class TestToolDefinitions:
    """Validate tool definition schemas."""

    def test_all_tools_defined(self):
        """All 4 expected tools should be defined."""
        tool_names = [t["function"]["name"] for t in TOOL_DEFINITIONS]
        assert "list_calendars" in tool_names
        assert "get_available_slots" in tool_names
        assert "create_event" in tool_names
        assert "get_upcoming_events" in tool_names

    def test_create_event_required_fields(self):
        """create_event should require summary, start_time, end_time."""
        create_tool = next(
            t for t in TOOL_DEFINITIONS if t["function"]["name"] == "create_event"
        )
        required = create_tool["function"]["parameters"]["required"]
        assert "summary" in required
        assert "start_time" in required
        assert "end_time" in required


class TestToolExecution:
    """Tests for the tool executor function."""

    @pytest.mark.asyncio
    async def test_list_calendars_tool(self, mock_credentials):
        """list_calendars tool should return calendar list."""
        mock_calendars = [
            {"id": "primary", "summary": "Main", "primary": True, "timezone": "UTC"}
        ]

        with patch("app.agent.list_calendars", new_callable=AsyncMock, return_value=mock_calendars):
            result = await _execute_tool("list_calendars", {}, mock_credentials)

        parsed = json.loads(result)
        assert parsed["status"] == "success"
        assert len(parsed["calendars"]) == 1

    @pytest.mark.asyncio
    async def test_get_available_slots_tool(self, mock_credentials):
        """get_available_slots tool should return slot list."""
        mock_slots = [
            {"start": "2026-05-16T09:00:00+00:00", "end": "2026-05-16T09:30:00+00:00",
             "duration_minutes": 30, "date": "2026-05-16", "day": "Monday", "time": "09:00 AM"}
        ]

        with patch("app.agent.get_available_slots", new_callable=AsyncMock, return_value=mock_slots):
            result = await _execute_tool(
                "get_available_slots",
                {"calendar_id": "primary", "date_from": "2026-05-16"},
                mock_credentials,
            )

        parsed = json.loads(result)
        assert parsed["status"] == "success"
        assert parsed["total_slots"] == 1

    @pytest.mark.asyncio
    async def test_create_event_tool(self, mock_credentials):
        """create_event tool should return event details."""
        mock_event = {
            "id": "event123",
            "summary": "Meeting",
            "start": "2026-05-16T10:00:00+00:00",
            "end": "2026-05-16T10:30:00+00:00",
            "link": "https://calendar.google.com/event?id=event123",
        }

        with patch("app.agent.create_event", new_callable=AsyncMock, return_value=mock_event):
            result = await _execute_tool(
                "create_event",
                {"summary": "Meeting", "start_time": "2026-05-16T10:00:00+00:00",
                 "end_time": "2026-05-16T10:30:00+00:00"},
                mock_credentials,
            )

        parsed = json.loads(result)
        assert parsed["status"] == "success"
        assert parsed["event"]["id"] == "event123"

    @pytest.mark.asyncio
    async def test_unknown_tool(self, mock_credentials):
        """Unknown tool names should return an error."""
        result = await _execute_tool("nonexistent_tool", {}, mock_credentials)
        parsed = json.loads(result)
        assert parsed["status"] == "error"

    @pytest.mark.asyncio
    async def test_tool_handles_calendar_error(self, mock_credentials):
        """Tool executor should catch CalendarAPIError gracefully."""
        from app.utils import CalendarAPIError

        with patch(
            "app.agent.list_calendars",
            new_callable=AsyncMock,
            side_effect=CalendarAPIError("API down"),
        ):
            result = await _execute_tool("list_calendars", {}, mock_credentials)

        parsed = json.loads(result)
        assert parsed["status"] == "error"
        assert parsed["error_type"] == "calendar_api_error"


class TestCalendarAgent:
    """Tests for the CalendarAgent class."""

    @pytest.mark.asyncio
    async def test_text_response(self, mock_credentials, sample_openai_text_response):
        """Agent should return text when LLM responds without tool calls."""
        with patch("app.agent.list_calendars", new_callable=AsyncMock, return_value=[
            {"id": "primary", "summary": "Main", "primary": True, "timezone": "UTC"}
        ]):
            agent = CalendarAgent("test-session", mock_credentials)

        # Mock the OpenAI client
        agent.client = AsyncMock()
        agent.client.chat.completions.create = AsyncMock(
            return_value=sample_openai_text_response
        )

        # Mock conversation manager
        agent.conversation.add_user_message = AsyncMock()
        agent.conversation.add_assistant_message = AsyncMock()
        agent.conversation.get_messages = AsyncMock(return_value=[])

        result = await agent.process_message("Hello!")

        assert result["type"] == "text"
        assert "help you schedule" in result["message"]

    @pytest.mark.asyncio
    async def test_tool_call_flow(
        self, mock_credentials, sample_openai_tool_call_response, sample_openai_text_response
    ):
        """Agent should execute tools and return final text response."""
        with patch("app.agent.list_calendars", new_callable=AsyncMock, return_value=[
            {"id": "primary", "summary": "Main", "primary": True, "timezone": "UTC"}
        ]):
            agent = CalendarAgent("test-session", mock_credentials)

        # Mock OpenAI to return tool call first, then text
        agent.client = AsyncMock()
        agent.client.chat.completions.create = AsyncMock(
            side_effect=[sample_openai_tool_call_response, sample_openai_text_response]
        )

        # Mock conversation
        agent.conversation.add_user_message = AsyncMock()
        agent.conversation.add_assistant_message = AsyncMock()
        agent.conversation.add_tool_result = AsyncMock()
        agent.conversation.get_messages = AsyncMock(return_value=[])

        # Mock the tool execution
        mock_slots = [{"start": "2026-05-16T09:00:00", "end": "2026-05-16T09:30:00",
                       "duration_minutes": 30, "date": "2026-05-16", "day": "Monday", "time": "09:00 AM"}]

        with patch("app.agent.get_available_slots", new_callable=AsyncMock, return_value=mock_slots):
            result = await agent.process_message("Book a meeting tomorrow")

        assert result["type"] in ("text", "slots")

    @pytest.mark.asyncio
    async def test_openai_error_handling(self, mock_credentials):
        """Agent should handle OpenAI API errors gracefully."""
        with patch("app.agent.list_calendars", new_callable=AsyncMock, return_value=[
            {"id": "primary", "summary": "Main", "primary": True, "timezone": "UTC"}
        ]):
            agent = CalendarAgent("test-session", mock_credentials)

        agent.client = AsyncMock()
        agent.client.chat.completions.create = AsyncMock(
            side_effect=Exception("OpenAI API timeout")
        )

        agent.conversation.add_user_message = AsyncMock()
        agent.conversation.add_assistant_message = AsyncMock()
        agent.conversation.get_messages = AsyncMock(return_value=[])

        result = await agent.process_message("Hello")

        assert result["type"] == "error"
        assert "trouble connecting" in result["message"]
