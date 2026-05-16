"""
Utilities — structured logging setup and custom exception hierarchy.

Logging: JSON-formatted via structlog for machine-readable logs.
Exceptions: Clean hierarchy for consistent error handling across the app.
"""

import sys
import logging

import structlog


# =============================================================================
# Custom Exception Hierarchy
# =============================================================================


class CalendarBotError(Exception):
    """Base exception for all application errors."""

    def __init__(self, message: str, detail: str | None = None):
        self.message = message
        self.detail = detail
        super().__init__(message)


class AuthenticationError(CalendarBotError):
    """Raised when OAuth tokens are missing, expired, or revoked."""
    pass


class CalendarAPIError(CalendarBotError):
    """Raised when Google Calendar API calls fail."""
    pass


class SlotUnavailableError(CalendarBotError):
    """Raised when a selected time slot is no longer available (race condition)."""
    pass


class AgentError(CalendarBotError):
    """Raised when the AI agent encounters an unrecoverable error."""
    pass


class ConversationError(CalendarBotError):
    """Raised when conversation history operations fail."""
    pass


# =============================================================================
# Structured Logging Setup
# =============================================================================


def setup_logging(log_level: str = "INFO") -> None:
    """
    Configure structlog for structured, JSON-formatted logging.

    - Development: colored, human-readable console output
    - Production: JSON lines for log aggregation

    Args:
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
    """
    # Determine if we're in a terminal (dev) or piped (prod)
    is_dev = sys.stderr.isatty()

    # Shared processors for all log entries
    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        # Filter sensitive data from logs
        _filter_sensitive_keys,
    ]

    if is_dev:
        # Dev: pretty-printed, colored output
        renderer = structlog.dev.ConsoleRenderer()
    else:
        # Prod: JSON lines
        renderer = structlog.processors.JSONRenderer()

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    # Configure stdlib logging to use structlog
    formatter = structlog.stdlib.ProcessorFormatter(
        processor=renderer,
        foreign_pre_chain=shared_processors,
    )

    handler = logging.StreamHandler()
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))

    # Silence noisy third-party loggers
    for logger_name in ["urllib3", "httpcore", "httpx", "googleapiclient"]:
        logging.getLogger(logger_name).setLevel(logging.WARNING)


def _filter_sensitive_keys(
    logger: logging.Logger,
    method_name: str,
    event_dict: dict,
) -> dict:
    """
    Remove sensitive data from log entries.

    Strips tokens, API keys, and other PII before logging.
    """
    sensitive_keys = {"token", "access_token", "refresh_token", "api_key", "password"}
    for key in sensitive_keys:
        if key in event_dict:
            event_dict[key] = "***REDACTED***"
    return event_dict


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Get a named logger instance."""
    return structlog.get_logger(name)
