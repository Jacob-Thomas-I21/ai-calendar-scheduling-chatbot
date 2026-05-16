"""
FastAPI Application — entry point for the AI Calendar Scheduling Chatbot.

Mounts:
    - /api/auth/* — OAuth 2.0 routes
    - /ws/chat/* — WebSocket chat endpoint
    - Global exception handlers for CalendarBotError hierarchy
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.database import init_database
from app.auth import router as auth_router
from app.chat import router as chat_router
from app.utils import (
    setup_logging,
    get_logger,
    CalendarBotError,
    AuthenticationError,
    CalendarAPIError,
    SlotUnavailableError,
    AgentError,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown lifecycle."""
    settings = get_settings()

    # Initialize logging
    setup_logging(settings.log_level)
    logger = get_logger(__name__)
    logger.info("application_starting", log_level=settings.log_level)

    # Initialize database
    await init_database()
    logger.info("application_ready")

    yield

    # Shutdown
    logger.info("application_shutting_down")


# Create FastAPI app
app = FastAPI(
    title="AI Calendar Scheduling Chatbot",
    description="An AI-powered chatbot that helps schedule appointments via Google Calendar",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS configuration
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# =============================================================================
# Global Exception Handlers
# =============================================================================


@app.exception_handler(AuthenticationError)
async def auth_error_handler(request: Request, exc: AuthenticationError):
    """Handle authentication errors — prompt re-login."""
    return JSONResponse(
        status_code=401,
        content={"error": exc.message, "type": "auth_error"},
    )


@app.exception_handler(CalendarAPIError)
async def calendar_error_handler(request: Request, exc: CalendarAPIError):
    """Handle Google Calendar API errors."""
    return JSONResponse(
        status_code=502,
        content={"error": exc.message, "type": "calendar_error"},
    )


@app.exception_handler(SlotUnavailableError)
async def slot_error_handler(request: Request, exc: SlotUnavailableError):
    """Handle slot availability conflicts."""
    return JSONResponse(
        status_code=409,
        content={"error": exc.message, "type": "slot_unavailable"},
    )


@app.exception_handler(AgentError)
async def agent_error_handler(request: Request, exc: AgentError):
    """Handle AI agent errors."""
    return JSONResponse(
        status_code=500,
        content={"error": exc.message, "type": "agent_error"},
    )


@app.exception_handler(CalendarBotError)
async def generic_app_error_handler(request: Request, exc: CalendarBotError):
    """Catch-all for any CalendarBotError subclass."""
    return JSONResponse(
        status_code=500,
        content={"error": exc.message, "type": "app_error"},
    )


# =============================================================================
# Mount Routers
# =============================================================================

app.include_router(auth_router)
app.include_router(chat_router)


# =============================================================================
# Health Check
# =============================================================================


@app.get("/api/health")
async def health_check():
    """Health check endpoint for monitoring."""
    return {"status": "healthy", "service": "ai-calendar-chatbot"}
