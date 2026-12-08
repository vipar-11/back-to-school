# ClassHub

A simple, mobile-first Python web application (**FastAPI + Jinja2 + self-contained CSS/JS + SQLite**) for students and parents to share, organize, and find class updates.

## Simple 2-Screen Design
- **Zero External CDN Dependencies:** Self-contained CSS and vanilla JS so it loads reliably even in offline or sandboxed environments.
- **Simple Sign Up:** Invite code, name, username, and password — no extra upfront configuration.
- **Two Core Screens Post-Login:**
  1. **Browse & Search (`/`):** View, filter (by category & subject), search (by keyword/tag), and check off items in one unified feed. Tap any post to view full details, inline text/image previews, and file downloads.
  2. **Post / Upload (`/post`):** One unified interface to post homework, reminders, class notes, worksheets, exam portions, daily recaps, or school info — with multi-file upload support (**text, Markdown, CSV, images, PDFs, MS Office `.doc/.docx/.xls/.xlsx/.ppt/.pptx`**, etc.).
     - **With AI (Optional):** Paste raw text and click **Auto-Categorize with AI** to automatically fill category, subject, title, date, and tags.
     - **Without AI (Manual Mode):** Leave `AI_API_KEY` empty and fill the same clean form manually.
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
- **Application settings** (app name, database URL, upload directory, AI provider base URL & model) live in `config.ini`.
- **Only the API key** lives in `.env` (gitignored):

```env
AI_API_KEY=fake-api-key-replace-me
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
