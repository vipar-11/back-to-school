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
    assert "Nothing posted yet" in r.text


def test_simple_signup_without_language_or_batch_fields(client: TestClient):
    _setup_admin(client)
    client.post("/auth/logout", follow_redirects=False)

    signup_page = client.get("/auth?tab=register")
    assert signup_page.status_code == 200
    assert "2nd Language" not in signup_page.text
    assert "3rd Language" not in signup_page.text
    assert "Lab Batch" not in signup_page.text

    reg = client.post(
        "/auth/register",
        data={
            "invite_code": "FAKE8A",
            "display_name": "Fake Name2",
            "username": "fake-student1",
            "password": "fake-passwd2",
        },
        follow_redirects=False,
    )
    assert reg.status_code == 303
    assert client.get("/").status_code == 200


def test_unified_post_browse_search_and_done_toggle(client: TestClient):
    _setup_admin(client)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    # Create two posts in different categories
    r1 = client.post(
        "/post",
        data={
            "category": "Homework",
            "subject": "Mathematics",
            "title": "Fake HW 1",
            "content": "Fake exercise questions 1 to 3",
            "relevant_date": tomorrow,
            "tags": "FakeTag1",
            "external_url": "",
        },
        follow_redirects=False,
    )
    assert r1.status_code == 303

    r2 = client.post(
        "/post",
        data={
            "category": "Reminder / Bring",
            "subject": "General",
            "title": "Fake Reminder 1",
            "content": "Fake packing reminder",
            "relevant_date": tomorrow,
            "tags": "FakeTag2",
            "external_url": "",
        },
        follow_redirects=False,
    )
    assert r2.status_code == 303

    # Browse all
    browse = client.get("/")
    assert "Fake HW 1" in browse.text
    assert "Fake Reminder 1" in browse.text

    # Filter by category
    hw_only = client.get("/?category=Homework")
    assert "Fake HW 1" in hw_only.text
    assert "Fake Reminder 1" not in hw_only.text

    # Search by keyword/tag
    search = client.get("/?q=FakeTag2")
    assert "Fake Reminder 1" in search.text
    assert "Fake HW 1" not in search.text

    # Toggle personal done state
    toggle = client.post("/posts/1/toggle-done")
    assert toggle.status_code == 200
    assert toggle.json()["is_done"] is True


def test_multi_format_uploads_and_text_preview(client: TestClient):
    _setup_admin(client)
    today = date.today().isoformat()

    resp = client.post(
        "/post",
        data={
            "category": "Notes / Worksheet",
            "subject": "Mathematics",
            "title": "Fake Notes Bundle 1",
            "content": "Fake notes description",
            "relevant_date": today,
            "tags": "Fake Chapter 5",
            "external_url": "",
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
    detail_url = resp.headers["location"].split("?")[0]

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
        "/post",
        data={
            "category": "Notes / Worksheet",
            "subject": "Mathematics",
            "title": "Fake Bad File",
            "relevant_date": today,
        },
        files=[("files", ("fake_bad.exe", b"MZ...", "application/octet-stream"))],
        follow_redirects=False,
    )
    assert bad.status_code == 303
    assert "Unsupported+file+type" in bad.headers["location"]


def test_ai_categorize_graceful_fallback_without_key(client: TestClient):
    _setup_admin(client)
    post_page = client.get("/post")
    assert post_page.status_code == 200
    assert "Manual Mode" in post_page.text

    resp = client.post(
        "/api/ai/categorize",
        json={"raw_text": "Fake math homework exercise 5.2 due tomorrow"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["available"] is False
    assert data["fields"] == {}
    assert "manual" in data["message"].lower()


def test_admin_invite_settings(client: TestClient):
    _setup_admin(client)
    settings_page = client.get("/settings")
    assert settings_page.status_code == 200
    assert "FAKE8A" in settings_page.text

    rot = client.post("/settings/rotate-invite", follow_redirects=False)
    assert rot.status_code == 303
    assert "FAKE8A" not in client.get("/settings").text
