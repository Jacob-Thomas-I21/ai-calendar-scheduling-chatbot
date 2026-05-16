"""Tests for the Calendar Service — slot algorithm and API wrapper."""

import pytest
from unittest.mock import patch, MagicMock
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.calendar_service import (
    _merge_busy_intervals,
    _compute_available_slots,
    list_calendars,
    get_available_slots,
    create_event,
)
from app.utils import CalendarAPIError, SlotUnavailableError


class TestMergeBusyIntervals:
    """Tests for the busy interval merging algorithm."""

    def test_empty_intervals(self):
        """No busy periods → empty result."""
        assert _merge_busy_intervals([]) == []

    def test_non_overlapping(self):
        """Non-overlapping intervals stay separate."""
        tz = ZoneInfo("UTC")
        intervals = [
            (datetime(2026, 5, 16, 9, 0, tzinfo=tz), datetime(2026, 5, 16, 10, 0, tzinfo=tz)),
            (datetime(2026, 5, 16, 11, 0, tzinfo=tz), datetime(2026, 5, 16, 12, 0, tzinfo=tz)),
        ]
        result = _merge_busy_intervals(intervals)
        assert len(result) == 2

    def test_overlapping_intervals(self):
        """Overlapping intervals are merged into one."""
        tz = ZoneInfo("UTC")
        intervals = [
            (datetime(2026, 5, 16, 9, 0, tzinfo=tz), datetime(2026, 5, 16, 10, 30, tzinfo=tz)),
            (datetime(2026, 5, 16, 10, 0, tzinfo=tz), datetime(2026, 5, 16, 11, 0, tzinfo=tz)),
        ]
        result = _merge_busy_intervals(intervals)
        assert len(result) == 1
        assert result[0][0] == datetime(2026, 5, 16, 9, 0, tzinfo=tz)
        assert result[0][1] == datetime(2026, 5, 16, 11, 0, tzinfo=tz)

    def test_adjacent_intervals(self):
        """Adjacent intervals (end == start) are merged."""
        tz = ZoneInfo("UTC")
        intervals = [
            (datetime(2026, 5, 16, 9, 0, tzinfo=tz), datetime(2026, 5, 16, 10, 0, tzinfo=tz)),
            (datetime(2026, 5, 16, 10, 0, tzinfo=tz), datetime(2026, 5, 16, 11, 0, tzinfo=tz)),
        ]
        result = _merge_busy_intervals(intervals)
        assert len(result) == 1

    def test_unsorted_intervals(self):
        """Unsorted intervals are sorted before merging."""
        tz = ZoneInfo("UTC")
        intervals = [
            (datetime(2026, 5, 16, 14, 0, tzinfo=tz), datetime(2026, 5, 16, 15, 0, tzinfo=tz)),
            (datetime(2026, 5, 16, 9, 0, tzinfo=tz), datetime(2026, 5, 16, 10, 0, tzinfo=tz)),
        ]
        result = _merge_busy_intervals(intervals)
        assert len(result) == 2
        assert result[0][0].hour == 9
        assert result[1][0].hour == 14

    def test_fully_contained_interval(self):
        """An interval fully inside another is absorbed."""
        tz = ZoneInfo("UTC")
        intervals = [
            (datetime(2026, 5, 16, 9, 0, tzinfo=tz), datetime(2026, 5, 16, 17, 0, tzinfo=tz)),
            (datetime(2026, 5, 16, 10, 0, tzinfo=tz), datetime(2026, 5, 16, 11, 0, tzinfo=tz)),
        ]
        result = _merge_busy_intervals(intervals)
        assert len(result) == 1
        assert result[0][0].hour == 9
        assert result[0][1].hour == 17


class TestComputeAvailableSlots:
    """Tests for the slot computation algorithm."""

    def test_fully_free_day(self):
        """A day with no meetings should have maximum slots."""
        tz = ZoneInfo("UTC")
        # Use a future Monday to avoid weekend skip
        target_date = datetime(2026, 5, 18, 0, 0, tzinfo=tz)  # Monday

        slots = _compute_available_slots(
            start_date=target_date,
            end_date=target_date.replace(hour=23, minute=59),
            busy_intervals=[],
            duration_minutes=30,
            working_hours_start=9,
            working_hours_end=18,
            tz=tz,
            now=target_date.replace(hour=0, minute=0),  # Start of day
        )

        # 9 hours of working time / 30 min slots = 18 slots
        assert len(slots) == 18

    def test_slots_respect_busy_periods(self):
        """Slots should not overlap with busy periods."""
        tz = ZoneInfo("UTC")
        target_date = datetime(2026, 5, 18, 0, 0, tzinfo=tz)  # Monday

        busy = [
            (
                datetime(2026, 5, 18, 10, 0, tzinfo=tz),
                datetime(2026, 5, 18, 11, 0, tzinfo=tz),
            ),
        ]

        slots = _compute_available_slots(
            start_date=target_date,
            end_date=target_date.replace(hour=23, minute=59),
            busy_intervals=busy,
            duration_minutes=30,
            working_hours_start=9,
            working_hours_end=18,
            tz=tz,
            now=target_date.replace(hour=0, minute=0),
        )

        # Should have 18 - 2 = 16 slots (10:00 and 10:30 blocked)
        assert len(slots) == 16

        # Verify no slot overlaps with the busy period
        for slot in slots:
            slot_start = datetime.fromisoformat(slot["start"])
            slot_end = datetime.fromisoformat(slot["end"])
            assert not (slot_start < datetime(2026, 5, 18, 11, 0, tzinfo=tz) and
                        slot_end > datetime(2026, 5, 18, 10, 0, tzinfo=tz))

    def test_skips_weekends(self):
        """No slots should be generated for Saturday or Sunday."""
        tz = ZoneInfo("UTC")
        # Saturday
        saturday = datetime(2026, 5, 16, 0, 0, tzinfo=tz)

        slots = _compute_available_slots(
            start_date=saturday,
            end_date=saturday.replace(hour=23, minute=59),
            busy_intervals=[],
            duration_minutes=30,
            working_hours_start=9,
            working_hours_end=18,
            tz=tz,
            now=saturday.replace(hour=0, minute=0),
        )

        assert len(slots) == 0

    def test_custom_working_hours(self):
        """Custom working hours should be respected."""
        tz = ZoneInfo("UTC")
        target_date = datetime(2026, 5, 18, 0, 0, tzinfo=tz)  # Monday

        slots = _compute_available_slots(
            start_date=target_date,
            end_date=target_date.replace(hour=23, minute=59),
            busy_intervals=[],
            duration_minutes=60,
            working_hours_start=10,
            working_hours_end=14,
            tz=tz,
            now=target_date.replace(hour=0, minute=0),
        )

        # 4 hours / 60 min = 4 slots
        assert len(slots) == 4

    def test_slot_format(self):
        """Slots should have the correct format."""
        tz = ZoneInfo("UTC")
        target_date = datetime(2026, 5, 18, 0, 0, tzinfo=tz)

        slots = _compute_available_slots(
            start_date=target_date,
            end_date=target_date.replace(hour=23, minute=59),
            busy_intervals=[],
            duration_minutes=30,
            working_hours_start=9,
            working_hours_end=10,
            tz=tz,
            now=target_date.replace(hour=0, minute=0),
        )

        assert len(slots) == 2
        slot = slots[0]
        assert "start" in slot
        assert "end" in slot
        assert "duration_minutes" in slot
        assert "date" in slot
        assert "day" in slot
        assert "time" in slot
        assert slot["duration_minutes"] == 30
        assert slot["day"] == "Monday"


class TestListCalendars:
    """Tests for the list_calendars function."""

    @pytest.mark.asyncio
    async def test_list_calendars_success(self, mock_credentials, mock_calendar_service):
        """Should return formatted calendar list."""
        with patch("app.calendar_service.build", return_value=mock_calendar_service):
            calendars = await list_calendars(mock_credentials)

        assert len(calendars) == 2
        assert calendars[0]["id"] == "primary"
        assert calendars[0]["primary"] is True
        assert calendars[1]["summary"] == "Work Calendar"


class TestCreateEvent:
    """Tests for event creation with race condition protection."""

    @pytest.mark.asyncio
    async def test_create_event_slot_conflict(self, mock_credentials):
        """Should raise SlotUnavailableError when slot is taken."""
        mock_service = MagicMock()

        # FreeBusy shows conflict
        mock_service.freebusy.return_value.query.return_value.execute.return_value = {
            "calendars": {
                "primary": {
                    "busy": [
                        {"start": "2026-05-16T10:00:00+05:30", "end": "2026-05-16T10:30:00+05:30"}
                    ]
                }
            }
        }

        with patch("app.calendar_service.build", return_value=mock_service):
            with pytest.raises(SlotUnavailableError):
                await create_event(
                    credentials=mock_credentials,
                    summary="Test Meeting",
                    start_time="2026-05-16T10:00:00+05:30",
                    end_time="2026-05-16T10:30:00+05:30",
                )
