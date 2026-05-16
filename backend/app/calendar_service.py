"""
Calendar Service — Google Calendar API wrapper and slot availability algorithm.

Responsibilities:
    - List user's calendars
    - Query free/busy information (FreeBusy API)
    - Compute available time slots from busy periods
    - Create calendar events
    - List upcoming events

The slot algorithm is the core logic:
    1. Query Google FreeBusy API for a date range
    2. Merge overlapping busy periods
    3. Generate available slots within working hours
    4. Return timezone-aware slot objects
"""

from datetime import datetime, timedelta, timezone, time as dt_time
from zoneinfo import ZoneInfo

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.utils import get_logger, CalendarAPIError, SlotUnavailableError

logger = get_logger(__name__)


def _build_calendar_service(credentials: Credentials):
    """Build Google Calendar API service client."""
    return build("calendar", "v3", credentials=credentials)


# =============================================================================
# Calendar Operations
# =============================================================================


async def list_calendars(credentials: Credentials) -> list[dict]:
    """
    List all calendars accessible by the authenticated user.

    Returns:
        List of dicts with keys: id, summary (name), primary, timezone
    """
    try:
        service = _build_calendar_service(credentials)
        result = service.calendarList().list().execute()

        calendars = []
        for cal in result.get("items", []):
            calendars.append({
                "id": cal["id"],
                "summary": cal.get("summary", "Untitled"),
                "primary": cal.get("primary", False),
                "timezone": cal.get("timeZone", "UTC"),
            })

        logger.info("calendars_listed", count=len(calendars))
        return calendars

    except HttpError as e:
        logger.error("list_calendars_failed", status=e.resp.status, error=str(e))
        raise CalendarAPIError(
            "Failed to list calendars. Please try again.",
            detail=f"Google API error: {e.resp.status}",
        )


async def get_available_slots(
    credentials: Credentials,
    calendar_id: str = "primary",
    date_from: str | None = None,
    date_to: str | None = None,
    duration_minutes: int = 30,
    working_hours_start: int = 9,
    working_hours_end: int = 18,
    timezone_str: str = "UTC",
) -> list[dict]:
    """
    Find available time slots for scheduling.

    Uses the FreeBusy API to get busy periods, then computes available
    slots within working hours. Respects timezone and configurable params.

    Args:
        credentials: Valid Google OAuth credentials
        calendar_id: Calendar to check (default: primary)
        date_from: Start date (ISO format, e.g. "2026-05-16"). Defaults to today.
        date_to: End date (ISO format). Defaults to 3 days from date_from.
        duration_minutes: Slot duration in minutes (default: 30)
        working_hours_start: Start of working day (24h, default: 9)
        working_hours_end: End of working day (24h, default: 18)
        timezone_str: IANA timezone (e.g., "Asia/Kolkata"). Defaults to UTC.

    Returns:
        List of available slot dicts with: start, end, duration_minutes, date, day
    """
    try:
        tz = ZoneInfo(timezone_str)
    except (KeyError, Exception):
        logger.warning("invalid_timezone", timezone=timezone_str)
        tz = timezone.utc

    now = datetime.now(tz)

    # Parse date range
    if date_from:
        try:
            start_date = datetime.strptime(date_from, "%Y-%m-%d").replace(tzinfo=tz)
            # Don't allow scheduling in the past
            if start_date.date() < now.date():
                start_date = now
        except ValueError:
            start_date = now
    else:
        start_date = now

    if date_to:
        try:
            end_date = datetime.strptime(date_to, "%Y-%m-%d").replace(tzinfo=tz)
            end_date = end_date.replace(hour=23, minute=59, second=59)
        except ValueError:
            end_date = start_date + timedelta(days=3)
    else:
        end_date = start_date + timedelta(days=3)

    # Ensure end_date has end-of-day time
    end_date = end_date.replace(hour=23, minute=59, second=59)

    # Query FreeBusy API
    try:
        service = _build_calendar_service(credentials)

        body = {
            "timeMin": start_date.isoformat(),
            "timeMax": end_date.isoformat(),
            "timeZone": timezone_str,
            "items": [{"id": calendar_id}],
        }

        freebusy_result = service.freebusy().query(body=body).execute()
        busy_periods = freebusy_result["calendars"].get(calendar_id, {}).get("busy", [])

        logger.info(
            "freebusy_queried",
            calendar_id=calendar_id,
            busy_count=len(busy_periods),
            date_range=f"{start_date.date()} to {end_date.date()}",
        )

    except HttpError as e:
        logger.error("freebusy_query_failed", status=e.resp.status, error=str(e))
        raise CalendarAPIError(
            "Failed to check calendar availability. Please try again.",
            detail=f"FreeBusy API error: {e.resp.status}",
        )

    # Parse busy periods into datetime objects
    busy_intervals = []
    for period in busy_periods:
        busy_start = datetime.fromisoformat(period["start"]).astimezone(tz)
        busy_end = datetime.fromisoformat(period["end"]).astimezone(tz)
        busy_intervals.append((busy_start, busy_end))

    # Merge overlapping busy periods
    busy_intervals = _merge_busy_intervals(busy_intervals)

    # Generate available slots
    slots = _compute_available_slots(
        start_date=start_date,
        end_date=end_date,
        busy_intervals=busy_intervals,
        duration_minutes=duration_minutes,
        working_hours_start=working_hours_start,
        working_hours_end=working_hours_end,
        tz=tz,
        now=now,
    )

    logger.info("slots_computed", count=len(slots))
    return slots


def _merge_busy_intervals(
    intervals: list[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    """
    Merge overlapping busy intervals.

    Example: [(9:00, 10:00), (9:30, 11:00)] → [(9:00, 11:00)]
    """
    if not intervals:
        return []

    sorted_intervals = sorted(intervals, key=lambda x: x[0])
    merged = [sorted_intervals[0]]

    for start, end in sorted_intervals[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            # Overlapping — extend the last interval
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))

    return merged


def _compute_available_slots(
    start_date: datetime,
    end_date: datetime,
    busy_intervals: list[tuple[datetime, datetime]],
    duration_minutes: int,
    working_hours_start: int,
    working_hours_end: int,
    tz: ZoneInfo,
    now: datetime,
) -> list[dict]:
    """
    Compute available time slots within working hours, excluding busy periods.

    Iterates through each day in the range, generates slots within working
    hours, and filters out any that overlap with busy intervals.
    """
    slots = []
    slot_duration = timedelta(minutes=duration_minutes)
    current_date = start_date.date()
    end_date_only = end_date.date()

    while current_date <= end_date_only:
        # Skip weekends (Saturday=5, Sunday=6)
        if current_date.weekday() >= 5:
            current_date += timedelta(days=1)
            continue

        day_start = datetime.combine(
            current_date,
            dt_time(hour=working_hours_start, minute=0),
            tzinfo=tz,
        )
        day_end = datetime.combine(
            current_date,
            dt_time(hour=working_hours_end, minute=0),
            tzinfo=tz,
        )

        # Generate slots for this day
        slot_start = day_start
        while slot_start + slot_duration <= day_end:
            slot_end = slot_start + slot_duration

            # Skip slots in the past
            if slot_end <= now:
                slot_start += slot_duration
                continue

            # For current day, adjust start to nearest future slot
            if slot_start < now:
                slot_start = slot_end
                continue

            # Check if slot conflicts with any busy interval
            is_busy = any(
                slot_start < busy_end and slot_end > busy_start
                for busy_start, busy_end in busy_intervals
            )

            if not is_busy:
                slots.append({
                    "start": slot_start.isoformat(),
                    "end": slot_end.isoformat(),
                    "duration_minutes": duration_minutes,
                    "date": current_date.isoformat(),
                    "day": current_date.strftime("%A"),
                    "time": slot_start.strftime("%I:%M %p"),
                })

            slot_start += slot_duration

        current_date += timedelta(days=1)

    return slots


# =============================================================================
# Event Operations
# =============================================================================


async def create_event(
    credentials: Credentials,
    calendar_id: str = "primary",
    summary: str = "Meeting",
    start_time: str = "",
    end_time: str = "",
    description: str = "",
    attendees: list[str] | None = None,
    timezone_str: str = "UTC",
) -> dict:
    """
    Create a new calendar event.

    Before creating, re-checks availability to prevent race conditions
    (another event booked between slot selection and confirmation).

    Args:
        credentials: Valid Google OAuth credentials
        calendar_id: Calendar to create event on
        summary: Event title
        start_time: ISO format start time
        end_time: ISO format end time
        description: Event description
        attendees: List of email addresses to invite
        timezone_str: IANA timezone

    Returns:
        Dict with event details: id, summary, start, end, link

    Raises:
        SlotUnavailableError: If the slot is no longer available
        CalendarAPIError: If event creation fails
    """
    # Re-check availability before booking (race condition protection)
    try:
        service = _build_calendar_service(credentials)

        freebusy_body = {
            "timeMin": start_time,
            "timeMax": end_time,
            "timeZone": timezone_str,
            "items": [{"id": calendar_id}],
        }
        freebusy_result = service.freebusy().query(body=freebusy_body).execute()
        busy = freebusy_result["calendars"].get(calendar_id, {}).get("busy", [])

        if busy:
            logger.warning(
                "slot_no_longer_available",
                start=start_time,
                end=end_time,
                conflicts=len(busy),
            )
            raise SlotUnavailableError(
                "This time slot is no longer available. Someone else may have booked it. "
                "Let me find other available slots for you.",
                detail=f"Conflict detected: {len(busy)} overlapping events",
            )

    except HttpError as e:
        if e.resp.status == 429:
            logger.warning("rate_limited_during_availability_check")
            # Proceed anyway — better to try and fail than block the user
        else:
            raise CalendarAPIError(
                "Failed to verify slot availability.",
                detail=f"FreeBusy check failed: {e.resp.status}",
            )

    # Create the event
    event_body = {
        "summary": summary,
        "description": description,
        "start": {
            "dateTime": start_time,
            "timeZone": timezone_str,
        },
        "end": {
            "dateTime": end_time,
            "timeZone": timezone_str,
        },
    }

    if attendees:
        event_body["attendees"] = [{"email": email} for email in attendees]

    try:
        event = service.events().insert(
            calendarId=calendar_id,
            body=event_body,
            sendUpdates="all" if attendees else "none",
        ).execute()

        result = {
            "id": event["id"],
            "summary": event.get("summary", ""),
            "start": event["start"].get("dateTime", event["start"].get("date", "")),
            "end": event["end"].get("dateTime", event["end"].get("date", "")),
            "link": event.get("htmlLink", ""),
        }

        logger.info(
            "event_created",
            event_id=result["id"],
            summary=result["summary"],
            start=result["start"],
        )
        return result

    except HttpError as e:
        logger.error("event_creation_failed", status=e.resp.status, error=str(e))
        raise CalendarAPIError(
            "Failed to create the calendar event. Please try again.",
            detail=f"Events API error: {e.resp.status}",
        )


async def get_upcoming_events(
    credentials: Credentials,
    calendar_id: str = "primary",
    days: int = 3,
    timezone_str: str = "UTC",
) -> list[dict]:
    """
    List upcoming events for the next N days.

    Args:
        credentials: Valid Google OAuth credentials
        calendar_id: Calendar to list events from
        days: Number of days ahead to look
        timezone_str: IANA timezone

    Returns:
        List of event dicts with: id, summary, start, end, all_day
    """
    try:
        tz = ZoneInfo(timezone_str)
    except (KeyError, Exception):
        tz = timezone.utc

    now = datetime.now(tz)
    time_max = now + timedelta(days=days)

    try:
        service = _build_calendar_service(credentials)

        events_result = service.events().list(
            calendarId=calendar_id,
            timeMin=now.isoformat(),
            timeMax=time_max.isoformat(),
            singleEvents=True,
            orderBy="startTime",
            maxResults=50,
        ).execute()

        events = []
        for event in events_result.get("items", []):
            start = event["start"].get("dateTime", event["start"].get("date", ""))
            end = event["end"].get("dateTime", event["end"].get("date", ""))
            events.append({
                "id": event["id"],
                "summary": event.get("summary", "No title"),
                "start": start,
                "end": end,
                "all_day": "date" in event["start"],
            })

        logger.info("upcoming_events_listed", count=len(events), days=days)
        return events

    except HttpError as e:
        logger.error("list_events_failed", status=e.resp.status, error=str(e))
        raise CalendarAPIError(
            "Failed to list upcoming events.",
            detail=f"Events API error: {e.resp.status}",
        )
