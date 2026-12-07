from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database import Base, get_db
from app.main import app


@pytest.fixture()
def client(tmp_path: Path):
    db_file = tmp_path / "test.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    original_upload_dir = settings.upload_dir
    original_ai_key = settings.ai_api_key
    settings.upload_dir = str(upload_dir)
    settings.ai_api_key = ""  # Ensure manual fallback mode during tests

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as tc:
        yield tc

    app.dependency_overrides.clear()
    settings.upload_dir = original_upload_dir
    settings.ai_api_key = original_ai_key


def _setup_admin(client: TestClient):
    resp = client.post(
        "/auth/setup",
        data={
            "class_name": "Fake Class 8A",
            "invite_code": "FAKE8A",
            "display_name": "Fake Name1",
            "username": "fake-admin1",
            "password": "fake-passwd1",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert "classhub_session" in resp.cookies


def test_health_and_first_setup_flow(client: TestClient):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["ai_enabled"] is False

    # Unauthenticated redirects to /auth
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/auth"

    # First-time setup screen shown because DB has zero pre-populated data
    r = client.get("/auth")
    assert r.status_code == 200
    assert "First-Time Class Setup" in r.text

    _setup_admin(client)
    r = client.get("/")
    assert r.status_code == 200
    assert "Fake Class 8A" in r.text
    assert "No homework due" in r.text


def test_member_registration_and_track_filtering(client: TestClient):
    _setup_admin(client)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    # Admin adds two homework items on different tracks
    client.post(
        "/add/homework",
        data={
            "subject": "Second Language",
            "title": "Fake HW 1 - Track A",
            "instructions": "Fake instructions 1",
            "submission_format": "Classwork Notebook",
            "due_date": tomorrow,
            "track": "2L:Tamil",
        },
        follow_redirects=False,
    )
    client.post(
        "/add/homework",
        data={
            "subject": "Second Language",
            "title": "Fake HW 2 - Track B",
            "instructions": "Fake instructions 2",
            "submission_format": "Classwork Notebook",
            "due_date": tomorrow,
            "track": "2L:Sanskrit",
        },
        follow_redirects=False,
    )

    # Logout and register a 2L:Tamil student
    client.post("/auth/logout", follow_redirects=False)
    reg = client.post(
        "/auth/register",
        data={
            "invite_code": "FAKE8A",
            "display_name": "Fake Name2",
            "username": "fake-student1",
            "password": "fake-passwd2",
            "second_lang": "Tamil",
            "third_lang": "Hindi",
            "lab_batch": "Batch 1",
        },
        follow_redirects=False,
    )
    assert reg.status_code == 303

    prep = client.get(f"/?prep_date={tomorrow}")
    assert prep.status_code == 200
    assert "Fake HW 1 - Track A" in prep.text
    assert "Fake HW 2 - Track B" not in prep.text


def test_checklist_daily_log_and_board(client: TestClient):
    _setup_admin(client)
    today = date.today().isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    # Add reminder and toggle checklist
    r = client.post(
        "/add/reminder",
        data={
            "category": "Bring Book",
            "title": "Fake Reminder 1",
            "details": "Fake reminder details",
            "target_date": tomorrow,
            "track": "All",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303

    toggle = client.post("/checklist/toggle", data={"item_type": "reminder", "item_id": 1})
    assert toggle.status_code == 200
    assert toggle.json()["is_done"] is True

    # Add daily recap
    r = client.post(
        "/add/daily",
        data={
            "log_date": today,
            "subject": "Mathematics",
            "summary": "Fake Daily Recap 1",
            "track": "All",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    daily = client.get(f"/daily?log_date={today}")
    assert "Fake Daily Recap 1" in daily.text

    # Add notebook status, lost & found, school info, and timetable period
    client.post(
        "/board/notebooks",
        data={"subject": "Science", "notebook_name": "Fake Notebook 1", "status": "Submitted to Teacher", "note": "Fake note"},
    )
    client.post(
        "/board/lostfound",
        data={"item_type": "Lost", "title": "Fake Lost Item 1", "description": "Fake description"},
    )
    client.post(
        "/board/info",
        data={"category": "Timings", "title": "Fake Info 1", "content": "Fake timing details", "url": ""},
    )
    client.post(
        "/board/admin/timetable",
        data={"day_type": "Monday", "period_number": 1, "subject": "Mathematics", "notes": ""},
    )

    assert "Fake Notebook 1" in client.get("/board?section=notebooks").text
    assert "Fake Lost Item 1" in client.get("/board?section=lostfound").text
    assert "Fake Info 1" in client.get("/board?section=info").text
    assert "Period 1: Mathematics" in client.get("/board?section=admin").text


def test_vault_multi_format_uploads_and_text_preview(client: TestClient):
    _setup_admin(client)
    today = date.today().isoformat()

    # Upload a text artifact, a fake PDF, and a fake DOCX
    resp = client.post(
        "/add/vault",
        data={
            "subject": "Mathematics",
            "chapter": "Fake Chapter 5",
            "resource_type": "Class Notes",
            "title": "Fake Notes Bundle 1",
            "description": "Fake notes description",
            "external_url": "",
            "track": "All",
            "resource_date": today,
        },
        files=[
            ("files", ("fake_math.txt", b"Fake math note line 1\nFake math note line 2", "text/plain")),
            ("files", ("fake_worksheet.pdf", b"%PDF-1.4 fake pdf content", "application/pdf")),
            (
                "files",
                (
                    "fake_handout.docx",
                    b"PK\x03\x04 fake docx",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            ),
        ],
        follow_redirects=False,
    )
    assert resp.status_code == 303
    detail_url = resp.headers["location"]

    detail = client.get(detail_url)
    assert detail.status_code == 200
    assert "Fake Notes Bundle 1" in detail.text
    assert "Fake math note line 1" in detail.text  # Inline text preview
    assert "fake_worksheet.pdf" in detail.text
    assert "fake_handout.docx" in detail.text

    # Download attachment
    dl = client.get("/attachments/1")
    assert dl.status_code == 200
    assert b"Fake math note line 1" in dl.content

    # Reject disallowed extension (.exe)
    bad = client.post(
        "/add/vault",
        data={
            "subject": "Mathematics",
            "chapter": "Ch 1",
            "resource_type": "Class Notes",
            "title": "Bad File",
            "resource_date": today,
        },
        files=[("files", ("malware.exe", b"MZ...", "application/octet-stream"))],
        follow_redirects=False,
    )
    assert bad.status_code == 303
    assert "Unsupported+file+type" in bad.headers["location"]


def test_ai_graceful_fallback_without_key(client: TestClient):
    _setup_admin(client)
    add_page = client.get("/add?tab=homework")
    assert add_page.status_code == 200
    assert "Manual Mode Active" in add_page.text

    resp = client.post(
        "/api/ai/parse",
        json={"raw_text": "Math HW Ex 5.2 Q1-3 due tomorrow", "entry_type": "homework"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["available"] is False
    assert data["fields"] == {}
    assert "manual" in data["message"].lower()
