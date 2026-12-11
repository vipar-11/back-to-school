# ClassHub

A simple, mobile-first Python web application (**FastAPI + Jinja2 + self-contained CSS/JS + SQLite**) for students and parents to share, organize, and find class updates.

## Core Screens
- **Zero External CDN Dependencies:** Self-contained CSS and vanilla JS so it loads reliably even in offline or sandboxed environments.
- **Simple Sign Up:** Invite code, name, username, and password — no extra upfront configuration.
- **Three Clear Screens Post-Login:**
  1. **Notebooks (`/notebooks`):** Clickable **Running Notebook per Subject**. Browse/search old notes by chapter or artifact type, or add new text notes with metadata (`date`, `subject`, `chapter`, `artifact_type`).
     - **Text-First + Sarvam AI OCR:** `.txt`/`.md` uploads convert directly offline; scanned images/PDFs convert to text via **Sarvam AI OCR** when `SARVAM_API_KEY` is configured (with graceful manual fallback).
     - **Bag-of-Words Checks & Balances (No RAG):** Automatically checks for duplicate notes in the same subject and alerts if the note text looks more relevant to a different subject.
  2. **Browse & Search (`/`):** View, filter, search, and check off class posts in one unified feed.
  3. **Post / Upload (`/post`):** One unified interface to post homework, reminders, worksheets, or announcements — with optional OpenAI-compatible AI Auto-Categorize.
- **Clean Start (No Pre-Populated Data):** Starts with an empty database and a first-time admin setup flow at `/auth`.

## Quick Start

```bash
# 1. Create virtual environment and install dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. (Optional) Adjust app settings in config.ini and add AI_API_KEY in .env

# 3. Run the application
uvicorn app.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000` in your browser.

## Configuration (`config.ini` + `.env`)
- **Application settings** (app name, database URL, upload directory, AI provider base URL & model, Sarvam AI OCR endpoint & language, Bag-of-Words duplicate threshold) live in `config.ini`.
- **Only API keys** live in `.env` (gitignored):

```env
AI_API_KEY=fake-api-key-replace-me
SARVAM_API_KEY=fake-sarvam-key-replace-me
```

And point `config.ini` to any OpenAI-compatible provider (OpenAI, Groq, DeepSeek, Ollama, etc.):

```ini
[ai]
base_url = https://api.groq.com/openai/v1
model = llama-3.3-70b-versatile
```

Leave `AI_API_KEY` empty (or omit `.env`) to run in pure manual mode.

## Testing with Synthetic Artifacts
Ready-to-upload text files and sample messages are available in `data/fake-artifacts/`.

Run automated tests:
```bash
pytest -v
```
