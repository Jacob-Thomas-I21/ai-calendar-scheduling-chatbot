"""
start.py — One-command startup script for the AI Calendar Chatbot.

Usage:
    python start.py          # Set up + run both backend and frontend
    python start.py --setup  # Only install dependencies (no run)
    python start.py --run    # Only run (skip setup)

Handles:
    1. Python venv creation + dependency installation
    2. Node.js dependency installation
    3. .env file generation with auto-generated keys
    4. Launching backend (uvicorn) and frontend (vite) concurrently
"""

import os
import sys
import subprocess
import shutil
import secrets
import argparse
from pathlib import Path


# =============================================================================
# Paths
# =============================================================================

ROOT_DIR = Path(__file__).parent.resolve()
BACKEND_DIR = ROOT_DIR / "backend"
FRONTEND_DIR = ROOT_DIR / "frontend"
VENV_DIR = ROOT_DIR / "venv"
ENV_FILE = ROOT_DIR / ".env"
ENV_EXAMPLE = ROOT_DIR / ".env.example"

# Platform-specific paths
if sys.platform == "win32":
    PYTHON_BIN = VENV_DIR / "Scripts" / "python.exe"
    PIP_BIN = VENV_DIR / "Scripts" / "pip.exe"
    UVICORN_BIN = VENV_DIR / "Scripts" / "uvicorn.exe"
else:
    PYTHON_BIN = VENV_DIR / "bin" / "python"
    PIP_BIN = VENV_DIR / "bin" / "pip"
    UVICORN_BIN = VENV_DIR / "bin" / "uvicorn"


# =============================================================================
# Helpers
# =============================================================================

def print_header(text):
    print(f"\n{'='*60}")
    print(f"  {text}")
    print(f"{'='*60}\n")


def print_step(text):
    print(f"  → {text}")


def print_success(text):
    print(f"  ✓ {text}")


def print_warning(text):
    print(f"  ⚠ {text}")


def print_error(text):
    print(f"  ✗ {text}", file=sys.stderr)


def run(cmd, cwd=None, check=True, shell=None):
    """Run a shell command with output streaming."""
    # On Windows, use shell=True by default to find .cmd files (npm, node, etc.)
    if shell is None:
        shell = sys.platform == "win32" or isinstance(cmd, str)
    result = subprocess.run(
        cmd,
        cwd=cwd,
        shell=shell,
        check=check,
        capture_output=False,
    )
    return result


def check_command(cmd):
    """Check if a command is available on PATH."""
    return shutil.which(cmd) is not None


# =============================================================================
# Setup Steps
# =============================================================================

def check_prerequisites():
    """Verify Python and Node.js are installed."""
    print_header("Checking Prerequisites")

    # Python 3.10+
    py_version = sys.version_info
    if py_version >= (3, 10):
        print_success(f"Python {py_version.major}.{py_version.minor}.{py_version.micro}")
    else:
        print_error(f"Python 3.10+ required (found {py_version.major}.{py_version.minor})")
        sys.exit(1)

    # Node.js
    if check_command("node"):
        result = subprocess.run("node --version", capture_output=True, text=True, shell=True)
        print_success(f"Node.js {result.stdout.strip()}")
    else:
        print_error("Node.js not found. Install from https://nodejs.org/")
        sys.exit(1)

    # npm
    if check_command("npm"):
        result = subprocess.run("npm --version", capture_output=True, text=True, shell=True)
        print_success(f"npm {result.stdout.strip()}")
    else:
        print_error("npm not found.")
        sys.exit(1)


def setup_backend():
    """Create venv and install Python dependencies."""
    print_header("Setting Up Backend")

    # Create venv if it doesn't exist
    if not VENV_DIR.exists():
        print_step("Creating Python virtual environment...")
        run([sys.executable, "-m", "venv", str(VENV_DIR)])
        print_success("Virtual environment created")
    else:
        print_success("Virtual environment already exists")

    # Install dependencies
    print_step("Installing Python dependencies...")
    run([str(PIP_BIN), "install", "-r", "requirements.txt"], cwd=BACKEND_DIR)
    print_success("Dependencies installed")


def setup_frontend():
    """Install Node.js dependencies."""
    print_header("Setting Up Frontend")

    node_modules = FRONTEND_DIR / "node_modules"
    if node_modules.exists():
        print_success("Node modules already installed")
    else:
        print_step("Installing Node.js dependencies...")
        run("npm install", cwd=FRONTEND_DIR)
        print_success("Dependencies installed")


def setup_env_file():
    """Create .env file with auto-generated security keys if it doesn't exist."""
    print_header("Setting Up Environment")

    if ENV_FILE.exists():
        print_success(".env file already exists")
        print_warning("Review your API keys in: .env")
        return

    print_step("Generating .env file with secure keys...")

    # Generate Fernet key
    try:
        from cryptography.fernet import Fernet
        fernet_key = Fernet.generate_key().decode()
    except ImportError:
        # If cryptography isn't installed yet (shouldn't happen after setup_backend)
        fernet_key = "GENERATE_WITH: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""

    secret_key = secrets.token_urlsafe(32)

    env_content = f"""# =============================================================================
# AI Calendar Scheduling Chatbot — Configuration
# Generated by start.py
# =============================================================================

# --- OpenAI ---
# Get your key at: https://platform.openai.com/api-keys
OPENAI_API_KEY=sk-your-openai-api-key-here

# --- Google OAuth 2.0 ---
# 1. Go to: https://console.cloud.google.com/apis/credentials
# 2. Create OAuth 2.0 Client ID (Web application)
# 3. Add redirect URI: http://localhost:8000/api/auth/google/callback
# 4. Enable Google Calendar API: https://console.cloud.google.com/apis/library/calendar-json.googleapis.com
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret
GOOGLE_REDIRECT_URI=http://localhost:8000/api/auth/google/callback

# --- Security (auto-generated — do not share) ---
ENCRYPTION_KEY={fernet_key}
SECRET_KEY={secret_key}

# --- App ---
CORS_ORIGINS=http://localhost:5173
LOG_LEVEL=INFO
"""

    ENV_FILE.write_text(env_content)
    print_success(".env file created with auto-generated security keys")
    print_warning("You MUST edit .env to add your:")
    print_warning("  1. OPENAI_API_KEY")
    print_warning("  2. GOOGLE_CLIENT_ID")
    print_warning("  3. GOOGLE_CLIENT_SECRET")


# =============================================================================
# Run Steps
# =============================================================================

def validate_env():
    """Check that required env vars are configured (not placeholder values)."""
    if not ENV_FILE.exists():
        print_error("No .env file found. Run: python start.py --setup")
        sys.exit(1)

    env_text = ENV_FILE.read_text()
    issues = []

    if "sk-your-openai-api-key-here" in env_text:
        issues.append("OPENAI_API_KEY is not configured")

    if "your-client-id" in env_text:
        issues.append("GOOGLE_CLIENT_ID is not configured")

    if "your-client-secret" in env_text:
        issues.append("GOOGLE_CLIENT_SECRET is not configured")

    if issues:
        print_header("⚠ Configuration Required")
        print_error("The following env vars need to be set in .env:")
        for issue in issues:
            print_error(f"  - {issue}")
        print()
        print_warning("Edit the file at:")
        print_warning(f"  {ENV_FILE}")
        print()

        response = input("  Continue anyway? (y/N): ").strip().lower()
        if response != "y":
            sys.exit(1)


def run_app():
    """Launch backend and frontend concurrently."""
    print_header("Starting Application")

    validate_env()

    print_step("Starting backend (FastAPI) on http://localhost:8000")
    print_step("Starting frontend (Vite) on http://localhost:5173")
    print()
    print("  Open your browser at: http://localhost:5173")
    print("  Press Ctrl+C to stop both servers")
    print()

    # Start backend
    backend_process = subprocess.Popen(
        [str(UVICORN_BIN), "app.main:app", "--reload", "--host", "0.0.0.0", "--port", "8000"],
        cwd=BACKEND_DIR,
    )

    # Start frontend
    frontend_process = subprocess.Popen(
        ["npm", "run", "dev"],
        cwd=FRONTEND_DIR,
        shell=True,
    )

    try:
        # Wait for either to exit
        backend_process.wait()
    except KeyboardInterrupt:
        print("\n\n  Shutting down...")
    finally:
        backend_process.terminate()
        frontend_process.terminate()

        try:
            backend_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            backend_process.kill()

        try:
            frontend_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            frontend_process.kill()

        print_success("Both servers stopped")


# =============================================================================
# Entry Point
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="AI Calendar Chatbot — Setup & Run",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python start.py          Full setup + run
  python start.py --setup  Install dependencies only
  python start.py --run    Run servers (skip setup)
  python start.py --test   Run test suite
        """,
    )
    parser.add_argument("--setup", action="store_true", help="Only install dependencies")
    parser.add_argument("--run", action="store_true", help="Only run (skip setup)")
    parser.add_argument("--test", action="store_true", help="Run test suite")

    args = parser.parse_args()

    print()
    print("  🗓️  AI Calendar Scheduling Chatbot")
    print("  ───────────────────────────────────")

    if args.test:
        # Run tests
        print_header("Running Tests")
        if not VENV_DIR.exists():
            print_error("Backend not set up. Run: python start.py --setup")
            sys.exit(1)
        pytest_bin = VENV_DIR / ("Scripts" if sys.platform == "win32" else "bin") / "pytest"
        run([str(pytest_bin), "tests/", "-v", "--tb=short"], cwd=BACKEND_DIR, check=False)
        return

    if args.run:
        # Skip setup, just run
        run_app()
        return

    # Full setup
    check_prerequisites()
    setup_backend()
    setup_env_file()
    setup_frontend()

    if args.setup:
        print_header("Setup Complete!")
        print("  Next steps:")
        print("  1. Edit backend/.env with your API keys")
        print("  2. Run: python start.py --run")
        return

    # Setup + Run
    print_header("Setup Complete — Starting Application")
    run_app()


if __name__ == "__main__":
    main()
