# ClassHub

A mobile-first Python web application (**FastAPI + Jinja2 + self-contained CSS/JS + SQLite**) designed to solve everyday student and parent coordination problems: daily prep checklists, "what happened in class" recaps, searchable notes/worksheets, exam portions, notebook tracking, and school FAQs.

## Key Features
- **Zero External CDN Dependencies:** Self-contained CSS and vanilla JS so it loads reliably even in offline or sandboxed environments.
- **Mobile-First 5-Tab Layout:**
  1. **Prep (Home):** Track-filtered (2L, 3L, Lab Batch) daily prep dashboard with timetable, checkable "What to Bring" reminders, Homework due (questions/instructions only), upcoming tests, and a 1-tap **Copy for WhatsApp** digest.
  2. **Daily Log:** Date-wise "What Happened Today" recap with linked notes and homework.
  3. **Vault:** Searchable & filterable repository for Class Notes, Textbook Markings, Worksheets, Exam Portions, and Past Papers. Supports multi-file uploads (**text, Markdown, CSV, images, PDFs, MS Office `.doc/.docx/.xls/.xlsx/.ppt/.pptx`**, etc.) with inline preview for text and images.
  4. **Quick Add (`+`):** Unified form with optional **OpenAI-compatible AI Smart Fill** (works with OpenAI, Groq, DeepSeek, Ollama, OpenRouter, etc.). Automatically falls back to pure manual mode when `AI_API_KEY` is not set.
  5. **Class Board:** Notebook submission tracker (*With Students / Submitted to Teacher / In Class Cupboard*), Lost & Found, School Info & FAQs, and Admin tools (timetable builder, holiday/half-day/Saturday overrides, invite code management).
- **Clean Start (No Pre-Populated Data):** The database starts completely empty. On first launch, visit `/auth` to create your class and admin account.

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

Open `http://127.0.0.1:8000` in your browser (or mobile emulator).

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
