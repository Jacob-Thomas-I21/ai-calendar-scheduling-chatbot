# AI Calendar Scheduling Chatbot

An AI-powered chatbot that helps users schedule appointments through natural language conversation, integrated with Google Calendar.

![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![OpenAI](https://img.shields.io/badge/OpenAI-GPT--4o--mini-412991?logo=openai&logoColor=white)

## Features

- **Natural Language Scheduling** — Tell the chatbot what you want to schedule in plain English
- **Smart Slot Detection** — Automatically finds available time slots using Google Calendar's FreeBusy API
- **Real-Time Chat** — WebSocket-based communication with streaming responses
- **Multi-Calendar Support** — Works with all calendars in your Google account
- **Secure by Design** — OAuth tokens encrypted at rest (Fernet), HTTP-only session cookies
- **Race Condition Protection** — Re-validates slot availability before booking
- **Interactive Slot Picker** — Visual card grid for selecting time slots

## Architecture Overview

```
┌─────────────────────────────────────────────────────────┐
│                    Frontend (React + Vite)               │
│  ┌──────────┐  ┌────────────┐  ┌──────────────────────┐ │
│  │ ChatWindow│  │ SlotPicker │  │ AuthButton           │ │
│  └─────┬─────┘  └──────┬─────┘  └──────────┬──────────┘ │
│        │               │                    │            │
│        └───────────────WebSocket─────────────┘            │
└─────────────────────────┬───────────────────────────────┘
                          │
┌─────────────────────────┴───────────────────────────────┐
│                    Backend (FastAPI)                      │
│  ┌──────────┐  ┌──────────────┐  ┌───────────────────┐  │
│  │ chat.py  │──│   agent.py   │──│ calendar_service.py│  │
│  │ WebSocket│  │ AI Agent     │  │ Google Calendar API│  │
│  └──────────┘  │ (Tool-Calling│  └───────────┬───────┘  │
│                │  Loop)       │               │          │
│                └──────┬───────┘               │          │
│                       │                       │          │
│                 ┌─────┴──────┐         ┌──────┴───────┐  │
│                 │ OpenAI API │         │ Google Cal   │  │
│                 │ GPT-4o-mini│         │ FreeBusy +   │  │
│                 │            │         │ Events API   │  │
│                 └────────────┘         └──────────────┘  │
└──────────────────────────────────────────────────────────┘
```

### How It Works

1. User sends a natural language message via WebSocket
2. AI Agent forwards it to OpenAI GPT-4o-mini with calendar tool definitions
3. LLM decides which tools to call (e.g., `get_available_slots`, `create_event`)
4. Agent executes the tools against Google Calendar API
5. Tool results are fed back to the LLM for a human-friendly response
6. Response is sent to the frontend with structured data (slots, confirmations)

**Key Design Decision**: The AI uses OpenAI's **structured tool-calling** — the LLM decides *when* to invoke calendar tools, and the backend executes them deterministically. No regex parsing, no fragile prompt extraction.

## Prerequisites

- **Python 3.12+**
- **Node.js 18+** and npm
- **Google Cloud Project** with Calendar API enabled
- **OpenAI API Key**

## Quick Start

```bash
# One command to set up and run everything:
python start.py

# Or step by step:
python start.py --setup   # Install all dependencies + generate .env
# Edit backend/.env with your API keys
python start.py --run     # Launch backend + frontend

# Run tests:
python start.py --test
```

The `start.py` script handles venv creation, dependency installation, `.env` generation (with auto-generated encryption keys), and launches both servers concurrently.

---

## Manual Setup Instructions

### 1. Clone the Repository

```bash
git clone https://github.com/your-username/ai-calendar-chatbot.git
cd ai-calendar-chatbot
```

### 2. Set Up Google Cloud Credentials

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project (or select existing)
3. Enable the **Google Calendar API**:
   - Navigate to APIs & Services → Library
   - Search for "Google Calendar API" → Enable
4. Create OAuth 2.0 credentials:
   - APIs & Services → Credentials → Create Credentials → OAuth Client ID
   - Application type: **Web application**
   - Authorized redirect URIs: `http://localhost:8000/api/auth/google/callback`
5. Download or note the **Client ID** and **Client Secret**

### 3. Set Up the Project

```bash
# Create virtual environment (at project root)
python -m venv venv

# Activate (Windows)
venv\Scripts\activate
# Activate (macOS/Linux)
source venv/bin/activate

# Install backend dependencies
pip install -r requirements.txt

# Install frontend dependencies
cd frontend && npm install && cd ..

# Create .env file from template
cp .env.example .env
```

Edit `.env` with your credentials:

```env
OPENAI_API_KEY=sk-your-key-here
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret
GOOGLE_REDIRECT_URI=http://localhost:8000/api/auth/google/callback
ENCRYPTION_KEY=<generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())">
SECRET_KEY=<generate with: python -c "import secrets; print(secrets.token_urlsafe(32))">
CORS_ORIGINS=http://localhost:5173
LOG_LEVEL=INFO
```

### 4. Run the Application

**Terminal 1 — Backend:**
```bash
cd backend
..\venv\Scripts\activate   # Windows
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**Terminal 2 — Frontend:**
```bash
cd frontend
npm run dev
```

Open http://localhost:5173 in your browser.

### 5. Run Tests

```bash
cd backend
..\venv\Scripts\activate
pytest tests/ -v
```

## Example Usage

1. **Connect Calendar**: Click "Connect Calendar" in the header → Authorize with Google
2. **Schedule a meeting**:
   - You: *"Book a team meeting tomorrow at 2pm for 1 hour"*
   - Bot: Checks availability → Shows open slots → Confirms details → Creates event
3. **Check availability**:
   - You: *"What's my schedule looking like this week?"*
   - Bot: Lists upcoming events from your calendar
4. **Browse time slots**:
   - You: *"Find me a 30-minute slot in the next 2 days"*
   - Bot: Queries FreeBusy API → Presents interactive slot cards

## Project Structure

```
AI Calendar Bot/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI entry + CORS + exception handlers
│   │   ├── config.py            # Pydantic Settings (env vars)
│   │   ├── database.py          # SQLite schema + async operations
│   │   ├── auth.py              # OAuth 2.0 + Fernet token encryption
│   │   ├── calendar_service.py  # Google Calendar API + slot algorithm
│   │   ├── agent.py             # AI agent + tool definitions + executor
│   │   ├── conversation.py      # Conversation history (SQLite-backed)
│   │   ├── chat.py              # WebSocket endpoint
│   │   └── utils.py             # Structured logging + exceptions
│   ├── tests/
│   │   ├── conftest.py          # Shared fixtures
│   │   ├── test_calendar.py     # Slot algorithm + API tests
│   │   ├── test_agent.py        # Tool-calling + agent tests
│   │   └── test_auth.py         # Encryption + OAuth tests
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── App.jsx              # Auth state + layout
│   │   ├── components/
│   │   │   ├── ChatWindow.jsx   # Chat UI + input + typing indicator
│   │   │   ├── MessageBubble.jsx# Message rendering (text/slots/confirm)
│   │   │   ├── SlotPicker.jsx   # Interactive time-slot cards
│   │   │   └── AuthButton.jsx   # Google Calendar connect/disconnect
│   │   ├── useWebSocket.js      # WebSocket hook (auto-reconnect)
│   │   └── index.css            # Design system (dark mode)
│   ├── index.html
│   ├── vite.config.js           # Dev proxy to backend
│   └── package.json
├── .env.example                 # Environment template
├── start.py                     # One-command setup + run script
├── README.md
└── .gitignore
```

## Known Limitations & Design Decisions

### Limitations
- **Single-user design** — SQLite is not optimized for concurrent access; suitable for demo/interview scope
- **No persistent sessions across restarts** — Active WebSocket conversations are lost on server restart (conversation history persists in SQLite)
- **OAuth consent screen** — Google shows an "unverified app" warning until the app is verified
- **No rate limiting** — The API doesn't implement rate limiting on incoming requests

### Design Decisions

| Decision | Rationale |
|---|---|
| **Tool-calling over prompt parsing** | Deterministic, testable, no regex fragility |
| **FreeBusy API over event listing** | More efficient, handles recurring events, respects privacy |
| **WebSocket over HTTP polling** | Real-time UX, streaming responses, lower latency |
| **SQLite over Postgres** | Zero-config for demo; trivially swappable |
| **Fernet over asymmetric encryption** | Proportionate to threat model; tokens are short-lived |
| **Flat file structure** | Every file earns its place; no folders for single files |

### Security Measures
- OAuth tokens encrypted at rest with Fernet symmetric encryption
- HTTP-only, SameSite session cookies
- CORS restricted to frontend origin
- Minimal OAuth scopes (`calendar.readonly` + `calendar.events`)
- Sensitive data (tokens, keys) excluded from structured logs
- Secrets loaded from `.env` (never committed to Git)

## Performance Optimisation

### Async I/O Throughout
Every I/O operation is non-blocking. FastAPI handlers, database operations (`aiosqlite`), and the OpenAI client (`AsyncOpenAI`) are all async — the server never blocks on a single request. This means one slow Calendar API call doesn't stall other users.

### Cached Configuration
Application settings are loaded once and cached via `@lru_cache`. The `get_settings()` function parses `.env` on first call, then returns the same instance for all subsequent requests — zero repeated file I/O.

### Efficient Slot Algorithm
The availability algorithm is O(n log n) where n = number of busy periods:
1. **Sort** busy intervals once
2. **Single-pass merge** of overlapping periods
3. **Linear scan** through working hours to find gaps

No redundant API calls — a single FreeBusy query covers the entire date range, regardless of how many events exist.

### Minimal LLM Round-Trips
The agent uses a tool-calling loop that typically resolves in **1–2 iterations** (one to call a tool, one to format the response). The `MAX_TOOL_ITERATIONS = 8` cap prevents runaway costs. Model choice (`gpt-4o-mini`) balances quality with speed and cost.

### Frontend Optimisations
- **WebSocket** instead of HTTP polling — no repeated connection overhead
- **Memoized slot grouping** (`useMemo`) — slot picker doesn't recompute on every render
- **Lazy auto-scroll** — only the chat container scrolls, not the full page
- **Exponential backoff reconnect** — prevents thundering herd on connection loss

### Scaling Considerations
| Current | At Scale |
|---|---|
| SQLite (single writer) | PostgreSQL + connection pooling (`asyncpg`) |
| In-process session state | Redis for session + conversation cache |
| Single server WebSocket | Redis pub/sub for cross-instance fan-out |
| `.env` key storage | AWS KMS / GCP Secret Manager |

## Tech Stack

| Component | Technology |
|---|---|
| Backend | Python 3.12 + FastAPI |
| AI/NLP | OpenAI GPT-4o-mini (tool-calling) |
| Calendar | Google Calendar API (official SDK) |
| Auth | OAuth 2.0 + Fernet encryption |
| Frontend | React 18 + Vite |
| Database | SQLite (aiosqlite) |
| Testing | pytest + pytest-asyncio |
| Logging | structlog (JSON) |

## License

MIT
