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
    original_sarvam_key = settings.sarvam_api_key
    settings.upload_dir = str(upload_dir)
    settings.ai_api_key = ""  # Ensure manual fallback mode during tests
    settings.sarvam_api_key = ""

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as tc:
        yield tc

    app.dependency_overrides.clear()
    settings.upload_dir = original_upload_dir
    settings.ai_api_key = original_ai_key
    settings.sarvam_api_key = original_sarvam_key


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
    assert "Running Subject Notebooks" in r.text

    b = client.get("/browse")
    assert b.status_code == 200
    assert "Nothing posted yet" in b.text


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
    browse = client.get("/browse")
    assert "Fake HW 1" in browse.text
    assert "Fake Reminder 1" in browse.text

    # Filter by category
    hw_only = client.get("/browse?category=Homework")
    assert "Fake HW 1" in hw_only.text
    assert "Fake Reminder 1" not in hw_only.text

    # Search by keyword/tag
    search = client.get("/browse?q=FakeTag2")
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


def test_running_subject_notebooks_bow_duplicate_and_relevance_checks(client: TestClient):
    _setup_admin(client)
    today = date.today().isoformat()

    # 1. Subject notebooks shelf lists Mathematics & English Literature
    shelf = client.get("/notebooks")
    assert shelf.status_code == 200
    assert "Mathematics" in shelf.text
    assert "English Literature" in shelf.text

    # 2. Add a Mathematics note with metadata
    math_text = (
        "Linear equations in one variable. Solve 3x - 7 = 14 using transposition. "
        "Calculate area, perimeter, and polygon angles using algebraic formulas."
    )
    add1 = client.post(
        "/notebooks/Mathematics/add",
        data={
            "target_subject": "Mathematics",
            "note_date": today,
            "chapter": "Fake Chapter 5 - Linear Equations",
            "artifact_type": "Class Notes",
            "title": "Fake Linear Equations Notes",
            "content": math_text,
            "source_filename": "fake_math_notes.txt",
        },
        follow_redirects=False,
    )
    assert add1.status_code == 303

    nb_view = client.get("/notebooks/Mathematics")
    assert nb_view.status_code == 200
    assert "Fake Chapter 5 - Linear Equations" in nb_view.text

    # 3. Duplicate Check (Bag-of-Words): submitting near-identical note triggers warning instead of saving
    dup = client.post(
        "/notebooks/Mathematics/add",
        data={
            "target_subject": "Mathematics",
            "note_date": today,
            "chapter": "Fake Chapter 5",
            "artifact_type": "Class Notes",
            "title": "Fake Linear Equations Notes Copy",
            "content": math_text,
        },
        follow_redirects=False,
    )
    assert dup.status_code == 200
    assert "Possible Duplicate" in dup.text

    # Override lets user save explicitly if desired
    dup_override = client.post(
        "/notebooks/Mathematics/add",
        data={
            "target_subject": "Mathematics",
            "note_date": today,
            "chapter": "Fake Chapter 5",
            "artifact_type": "Class Notes",
            "title": "Fake Linear Equations Notes Override",
            "content": math_text,
            "confirm_override": "yes",
        },
        follow_redirects=False,
    )
    assert dup_override.status_code == 303

    # 4. Subject Relevance Check (Bag-of-Words): posting Math content into English Literature alerts
    mismatch = client.post(
        "/notebooks/English%20Literature/add",
        data={
            "target_subject": "English Literature",
            "note_date": today,
            "chapter": "Fake Unit 1",
            "artifact_type": "Class Notes",
            "title": "Fake Equations and Algebra",
            "content": math_text,
        },
        follow_redirects=False,
    )
    assert mismatch.status_code == 200
    assert "Subject mismatch alert" in mismatch.text
    assert "Mathematics" in mismatch.text

    # 5. Live JSON check endpoint
    live = client.post(
        "/api/notebooks/check",
        json={
            "subject": "English Literature",
            "title": "Fake Algebra",
            "chapter": "Fake Ch 1",
            "content": math_text,
        },
    )
    assert live.status_code == 200
    live_data = live.json()
    assert live_data["has_warnings"] is True
    assert live_data["relevance"]["is_relevant"] is False
    assert live_data["relevance"]["suggested_subject"] == "Mathematics"


def test_notebook_ocr_direct_text_and_sarvam_fallback(client: TestClient):
    _setup_admin(client)

    # Direct text file extraction works offline without Sarvam key
    txt_resp = client.post(
        "/api/notebooks/ocr",
        files={"file": ("fake_notes.txt", b"Fake line 1\nFake line 2", "text/plain")},
    )
    assert txt_resp.status_code == 200
    txt_data = txt_resp.json()
    assert txt_data["ok"] is True
    assert txt_data["method"] == "direct_text"
    assert "Fake line 1" in txt_data["text"]

    # Scanned image gracefully falls back to manual mode when SARVAM_API_KEY is empty
    img_resp = client.post(
        "/api/notebooks/ocr",
        files={"file": ("fake_scan.png", b"\x89PNG\r\n\x1a\nfakebytes", "image/png")},
    )
    assert img_resp.status_code == 200
    img_data = img_resp.json()
    assert img_data["ok"] is False
    assert img_data["method"] == "manual_fallback"
    assert "SARVAM_API_KEY" in img_data["message"]


def test_multipage_process_and_docx_extraction(client: TestClient):
    import io
    import zipfile

    _setup_admin(client)

    # Camera mode hides review form until OCR completes
    add_cam = client.get("/notebooks/Science/add?mode=camera")
    assert add_cam.status_code == 200
    assert 'capture="environment"' in add_cam.text
    assert 'id="step-review-card"' in add_cam.text

    # Build a tiny valid .docx in memory
    docx_buf = io.BytesIO()
    with zipfile.ZipFile(docx_buf, "w") as zf:
        zf.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>Fake force and pressure notes from Word</w:t></w:r></w:p></w:body>"
            "</w:document>",
        )

    proc = client.post(
        "/api/notebooks/process",
        data={"subject": "Science"},
        files=[
            ("files", ("fake_page1.txt", b"Fake page 1 gravity and friction notes", "text/plain")),
            (
                "files",
                (
                    "fake_page2.docx",
                    docx_buf.getvalue(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            ),
        ],
    )
    assert proc.status_code == 200
    pdata = proc.json()
    assert pdata["ok"] is True
    # Kept as 2 individual HTML files — NOT merged into a single text file!
    assert len(pdata["pages"]) == 2
    assert pdata["pages"][0]["html_filename"].endswith(".html")
    assert pdata["pages"][1]["html_filename"].endswith(".html")
    assert pdata["pages"][0]["html_filename"] != pdata["pages"][1]["html_filename"]

    p1_html = client.get(pdata["pages"][0]["html_preview_url"]).text
    p2_html = client.get(pdata["pages"][1]["html_preview_url"]).text
    assert "Fake page 1 gravity and friction notes" in p1_html
    assert "Fake force and pressure notes from Word" in p2_html
    assert pdata["checks"]["relevance"]["is_relevant"] is True


def test_sarvam_html_table_sanitization_and_rendering(client: TestClient):
    _setup_admin(client)
    today = date.today().isoformat()

    raw_html = (
        "<html><body><h3>Fake Pressure Table</h3>"
        "<script>alert('xss')</script>"
        "<table onclick=\"alert(1)\"><tr><th>Force (N)</th><th>Area (m2)</th><th>Pressure (Pa)</th></tr>"
        "<tr><td>120</td><td>0.4</td><td>300</td></tr></table></body></html>"
    )
    resp = client.post(
        "/notebooks/Science/add",
        data={
            "target_subject": "Science",
            "note_date": today,
            "chapter": "Fake Chapter 3 - Force and Pressure",
            "artifact_type": "Class Notes",
            "title": "Fake HTML Table Note",
            "content": raw_html,
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303

    # Table of Contents shows the item; clicking through opens its contents view
    toc_view = client.get("/notebooks/Science")
    assert toc_view.status_code == 200
    assert "Table of Contents" in toc_view.text
    assert "Fake Chapter 3 - Force and Pressure" in toc_view.text

    view = client.get("/notebooks/Science/view?topic=Fake+Chapter+3+-+Force+and+Pressure")
    assert view.status_code == 200
    assert 'class="note-html-content"' in view.text
    assert "<th>Force (N)</th>" in view.text
    assert "<td>300</td>" in view.text
    assert "<script>" not in view.text
    assert "onclick=" not in view.text


def test_keep_original_image_alongside_individual_html_pages_and_redo_ocr(client: TestClient):
    import json

    _setup_admin(client)
    today = date.today().isoformat()

    # Upload 2 pages: an untouched HTML table file + a fake scanned PNG
    html_bytes = (
        b"<!DOCTYPE html><html><head><style>table{border-collapse:collapse;}</style></head>"
        b"<body><table><tr><th>Fake Element</th><th>Symbol</th></tr><tr><td>Oxygen</td><td>O</td></tr></table></body></html>"
    )
    png_bytes = b"\x89PNG\r\n\x1a\nfake-image-bytes"

    proc = client.post(
        "/api/notebooks/process",
        data={"subject": "Science"},
        files=[
            ("files", ("fake_table_p1.html", html_bytes, "text/html")),
            ("files", ("fake_scan_p2.png", png_bytes, "image/png")),
        ],
    )
    assert proc.status_code == 200
    pdata = proc.json()
    assert pdata["ok"] is True
    assert len(pdata["pages"]) == 2
    assert pdata["pages"][0]["html_filename"].endswith(".html")
    assert pdata["pages"][1]["stored_filename"].endswith(".png")

    # Save the note with its individual pages (no manual content required!)
    save = client.post(
        "/notebooks/Science/add",
        data={
            "target_subject": "Science",
            "note_date": today,
            "chapter": "Fake Chapter 4 - Elements",
            "artifact_type": "Class Notes",
            "title": "Fake Multi-Page Elements Note",
            "content": "",
            "saved_pages_json": json.dumps(pdata["pages"]),
        },
        follow_redirects=False,
    )
    assert save.status_code == 303

    # Table of Contents lists the entry with 2 pages; clicking through opens the paginated viewer
    toc = client.get("/notebooks/Science")
    assert toc.status_code == 200
    assert "Fake Chapter 4 - Elements" in toc.text
    assert "2 pages" in toc.text

    view = client.get("/notebooks/Science/view?topic=Fake+Chapter+4+-+Elements")
    assert view.status_code == 200
    assert "2 pages" in view.text
    assert "/notebook-pages/1/html" in view.text
    assert "/notebook-pages/2/original?inline=true" in view.text
    assert "/pages/1/redo-ocr" in view.text
    assert "/pages/2/redo-ocr" in view.text

    # Page 1's HTML is served completely as-is (including <style> and <table>!)
    p1_html_resp = client.get("/notebook-pages/1/html")
    assert p1_html_resp.status_code == 200
    assert "<style>table{border-collapse:collapse;}</style>" in p1_html_resp.text
    assert "<th>Fake Element</th>" in p1_html_resp.text

    # Page 2's original image is served directly
    p2_img_resp = client.get("/notebook-pages/2/original?inline=true")
    assert p2_img_resp.status_code == 200
    assert p2_img_resp.content == png_bytes

    # Per-page Redo OCR works on Page 1
    redo = client.post("/notebooks/Science/notes/1/pages/1/redo-ocr", follow_redirects=False)
    assert redo.status_code == 303
    assert "Re-ran+OCR+for+Page+1" in redo.headers["location"]


def test_smart_chapter_picker_existing_and_new_chapter(client: TestClient):
    _setup_admin(client)
    today = date.today().isoformat()

    # 1. Create a first note with a new chapter using chapter_select=__new__ + chapter_new
    r1 = client.post(
        "/notebooks/Science/add",
        data={
            "target_subject": "Science",
            "note_date": today,
            "chapter_select": "__new__",
            "chapter_new": "Fake Chapter 1 - Cells",
            "artifact_type": "Class Notes",
            "title": "Fake Cell Structure Notes",
            "content": "Fake cell nucleus cytoplasm and mitochondria notes.",
        },
        follow_redirects=False,
    )
    assert r1.status_code == 303

    # 2. Next time user visits Add Note, "Fake Chapter 1 - Cells" appears in the existing entries dropdown
    add_page = client.get("/notebooks/Science/add?mode=manual")
    assert add_page.status_code == 200
    assert "Fake Chapter 1 - Cells" in add_page.text
    assert "+ Add a new topic..." in add_page.text

    # 3. User selects the existing chapter directly via chapter_select
    r2 = client.post(
        "/notebooks/Science/add",
        data={
            "target_subject": "Science",
            "note_date": today,
            "chapter_select": "Fake Chapter 1 - Cells",
            "chapter_new": "",
            "artifact_type": "Worksheet",
            "title": "Fake Cell Diagram Worksheet",
            "content": "Fake plant animal organ specimen laboratory observation.",
        },
        follow_redirects=False,
    )
    assert r2.status_code == 303

    # Table of Contents groups both notes under 1 TOC topic
    toc_view = client.get("/notebooks/Science")
    assert toc_view.status_code == 200
    assert "Fake Chapter 1 - Cells" in toc_view.text
    assert "1 topic" in toc_view.text

    # Notebooks landing page shows topic count (1 topic) instead of note count
    shelf = client.get("/")
    assert "1 topic" in shelf.text
    assert "notes</span>" not in shelf.text

    # Clicking that TOC item shows both entries inside it
    topic_view = client.get("/notebooks/Science/view?topic=Fake+Chapter+1+-+Cells")
    assert topic_view.status_code == 200
    assert "Fake cell nucleus cytoplasm" in topic_view.text
    assert "Fake plant animal organ" in topic_view.text


def test_simplified_upload_ui_and_admin_only_ocr_controls(client: TestClient):
    import json

    _setup_admin(client)
    today = date.today().isoformat()

    # 1. Subject page has single "+ Add Topic" button
    subj_page = client.get("/notebooks/Science")
    assert "+ Add Topic" in subj_page.text
    assert "Scan Note" not in subj_page.text
    assert "Upload e-Doc" not in subj_page.text

    # 2. Add Topic page has no Type Manually / Note Title / Optional Summary / Artifact Type / trim sliders
    add_page = client.get("/notebooks/Science/add")
    assert add_page.status_code == 200
    assert "Type Manually" not in add_page.text
    assert "Note Title" not in add_page.text
    assert "Optional Summary" not in add_page.text
    assert "Artifact Type" not in add_page.text
    assert 'type="range"' not in add_page.text
    assert "js-crop-modal" in add_page.text

    # 3. Upload a scanned PNG and save WITHOUT providing a title (auto-generated from chapter + artifact)
    png_bytes = b"\x89PNG\r\n\x1a\nfake-image-bytes"
    proc = client.post(
        "/api/notebooks/process",
        data={"subject": "Science"},
        files=[("files", ("fake_page.png", png_bytes, "image/png"))],
    )
    pages = proc.json()["pages"]
    save = client.post(
        "/notebooks/Science/add",
        data={
            "target_subject": "Science",
            "note_date": today,
            "chapter_select": "__new__",
            "chapter_new": "Fake Chapter 2 - Light",
            "artifact_type": "Class Notes",
            "saved_pages_json": json.dumps(pages),
        },
        follow_redirects=False,
    )
    assert save.status_code == 303

    # Admin sees Redo OCR on the item contents view
    admin_view = client.get("/notebooks/Science/view?topic=Fake+Chapter+2+-+Light")
    assert "Fake Chapter 2 - Light" in admin_view.text
    assert "Redo OCR" in admin_view.text

    # 4. Log out and sign up as regular student -> OCR output & Redo OCR are hidden and 403-protected
    client.post("/auth/logout", follow_redirects=False)
    client.post(
        "/auth/register",
        data={
            "invite_code": "FAKE8A",
            "display_name": "Fake Name2",
            "username": "fake-student1",
            "password": "fake-passwd2",
        },
        follow_redirects=False,
    )
    student_view = client.get("/notebooks/Science/view?topic=Fake+Chapter+2+-+Light")
    assert student_view.status_code == 200
    assert "Fake Chapter 2 - Light" in student_view.text
    assert "Redo OCR" not in student_view.text
    assert "View OCR Output" not in student_view.text

    # Direct POST to Redo OCR is forbidden (403) for students
    redo_forbidden = client.post("/notebooks/Science/notes/1/pages/1/redo-ocr", follow_redirects=False)
    assert redo_forbidden.status_code == 403


def test_reorder_topics_and_add_and_reorder_pages_within_topic(client: TestClient):
    import json

    _setup_admin(client)
    today = date.today().isoformat()

    # Create two topics in Science
    client.post(
        "/notebooks/Science/add",
        data={
            "target_subject": "Science",
            "note_date": today,
            "chapter_select": "__new__",
            "chapter_new": "Fake Topic Alpha",
            "artifact_type": "Class Notes",
            "content": "Fake alpha force gravity friction notes",
        },
        follow_redirects=False,
    )
    client.post(
        "/notebooks/Science/add",
        data={
            "target_subject": "Science",
            "note_date": today,
            "chapter_select": "__new__",
            "chapter_new": "Fake Topic Beta",
            "artifact_type": "Worksheet",
            "content": "Fake beta lens mirror reflection light notes",
        },
        follow_redirects=False,
    )

    # Verify both topics appear in Table of Contents, then move Beta up above Alpha
    toc_before = client.get("/notebooks/Science?reorder=1").text
    assert "Fake Topic Alpha" in toc_before
    assert "Fake Topic Beta" in toc_before

    # Move whichever is second up to first
    first_pos_alpha = toc_before.index("Fake Topic Alpha")
    first_pos_beta = toc_before.index("Fake Topic Beta")
    second_topic = "Fake Topic Beta" if first_pos_alpha < first_pos_beta else "Fake Topic Alpha"
    first_topic = "Fake Topic Alpha" if second_topic == "Fake Topic Beta" else "Fake Topic Beta"

    mv = client.post(
        "/notebooks/Science/reorder-topics",
        data={"topic": second_topic, "direction": "up"},
        follow_redirects=False,
    )
    assert mv.status_code == 303
    toc_after = client.get("/notebooks/Science").text
    assert toc_after.index(second_topic) < toc_after.index(first_topic)

    # Now upload Page 1 into Fake Topic Alpha, then use "+ Add Pages" to append Page 2
    p1 = client.post(
        "/api/notebooks/process",
        data={"subject": "Science"},
        files=[("files", ("fake_p1.png", b"\x89PNG\r\n\x1a\np1", "image/png"))],
    ).json()["pages"]
    client.post(
        "/notebooks/Science/add",
        data={
            "target_subject": "Science",
            "note_date": today,
            "chapter_select": "Fake Topic Alpha",
            "artifact_type": "Class Notes",
            "saved_pages_json": json.dumps(p1),
        },
        follow_redirects=False,
    )

    # Add Pages pre-selects Fake Topic Alpha
    add_more = client.get("/notebooks/Science/add?topic=Fake+Topic+Alpha")
    assert add_more.status_code == 200
    assert 'data-preselected="Fake Topic Alpha"' in add_more.text

    p2 = client.post(
        "/api/notebooks/process",
        data={"subject": "Science"},
        files=[("files", ("fake_p2.png", b"\x89PNG\r\n\x1a\np2", "image/png"))],
    ).json()["pages"]
    client.post(
        "/notebooks/Science/add",
        data={
            "target_subject": "Science",
            "note_date": today,
            "chapter_select": "Fake Topic Alpha",
            "artifact_type": "Class Notes",
            "saved_pages_json": json.dumps(p2),
        },
        follow_redirects=False,
    )

    # Normal topic view shows single "Edit" button (not separate Reorder Pages / + Add Pages)
    topic_normal = client.get("/notebooks/Science/view?topic=Fake+Topic+Alpha").text
    assert ">Edit<" in topic_normal
    assert "+ Add Pages" not in topic_normal
    assert "Reorder Pages" not in topic_normal

    # Edit mode (?edit=1) reveals + Add Pages, reorder arrows, and Delete page buttons
    topic_before = client.get("/notebooks/Science/view?topic=Fake+Topic+Alpha&edit=1").text
    assert "+ Add Pages" in topic_before
    assert topic_before.index("fake_p1.png") < topic_before.index("fake_p2.png")

    # Move page 2 (id=2) UP above page 1 (id=1)
    rp = client.post(
        "/notebooks/Science/reorder-pages",
        data={"topic": "Fake Topic Alpha", "page_id": "2", "direction": "up"},
        follow_redirects=False,
    )
    assert rp.status_code == 303

    topic_after = client.get("/notebooks/Science/view?topic=Fake+Topic+Alpha&edit=1").text
    assert topic_after.index("fake_p2.png") < topic_after.index("fake_p1.png")

    # Delete page 1 (id=1) individually from inside Edit mode
    del_pg = client.post(
        "/notebooks/Science/notes/3/pages/1/delete",
        data={"topic": "Fake Topic Alpha"},
        follow_redirects=False,
    )
    assert del_pg.status_code == 303
    topic_after_del = client.get("/notebooks/Science/view?topic=Fake+Topic+Alpha&edit=1").text
    assert "fake_p2.png" in topic_after_del
    assert "fake_p1.png" not in topic_after_del
    assert "js-edit-saved-crop" in topic_after_del

    # Replace image on page 2 (simulating Crop & Save inside Edit mode)
    cropped_bytes = b"\xff\xd8\xff\xe0fake-cropped-jpeg-bytes"
    rep = client.post(
        "/notebooks/Science/notes/4/pages/2/replace-image",
        files={"file": ("fake_p2.jpg", cropped_bytes, "image/jpeg")},
    )
    assert rep.status_code == 200
    assert rep.json()["ok"] is True
    assert client.get("/notebook-pages/2/original?inline=true").content == cropped_bytes

    # Recent Activity page shows latest notebook activity and bottom nav has only Notebooks & Recent Activity
    recent = client.get("/recent")
    assert recent.status_code == 200
    assert "Recent Activity" in recent.text
    assert "Fake Topic Alpha" in recent.text
    assert "Fake Topic Beta" in recent.text
    assert "/browse" not in recent.text
    assert 'href="/post"' not in recent.text


def test_5x9_timetable_admin_edit_and_student_readonly(client: TestClient):
    _setup_admin(client)

    # Global Timetable modal & Ask Chatbot button appear on main pages
    home = client.get("/")
    assert "js-open-timetable-btn" in home.text
    assert "js-open-chat-btn" in home.text

    # Admin designs 5-day x 9-period timetable
    edit_page = client.get("/timetable/edit")
    assert edit_page.status_code == 200
    assert "slot_Monday_1" in edit_page.text
    assert "slot_Friday_9" in edit_page.text

    save = client.post(
        "/timetable/edit",
        data={
            "slot_Monday_1": "Mathematics",
            "slot_Monday_2": "Science",
            "slot_Friday_9": "Library",
        },
        follow_redirects=False,
    )
    assert save.status_code == 303

    # Read-only JSON API returns full 5x9 grid
    api_tt = client.get("/api/timetable")
    assert api_tt.status_code == 200
    tt = api_tt.json()
    assert len(tt["days"]) == 5
    assert len(tt["periods"]) == 9
    assert tt["grid"]["Monday"]["1"] == "Mathematics"
    assert tt["grid"]["Monday"]["2"] == "Science"
    assert tt["grid"]["Friday"]["9"] == "Library"

    # Regular student can read timetable API but gets 403 on /timetable/edit
    client.post("/auth/logout", follow_redirects=False)
    client.post(
        "/auth/register",
        data={
            "invite_code": "FAKE8A",
            "display_name": "Fake Name2",
            "username": "fake-student1",
            "password": "fake-passwd2",
        },
        follow_redirects=False,
    )
    assert client.get("/api/timetable").status_code == 200
    assert client.get("/api/timetable").json()["is_admin"] is False
    assert client.get("/timetable/edit").status_code == 403
    assert client.post("/timetable/edit", data={"slot_Monday_1": "Hacked"}).status_code == 403


def test_readonly_chatbot_tools_timetable_recent_and_topic_links(client: TestClient):
    _setup_admin(client)
    today = date.today().isoformat()

    # Populate timetable & two notebook topics
    client.post(
        "/timetable/edit",
        data={"slot_Monday_1": "Mathematics", "slot_Monday_2": "English Literature"},
        follow_redirects=False,
    )
    client.post(
        "/notebooks/English%20Literature/add",
        data={
            "target_subject": "English Literature",
            "note_date": today,
            "chapter_select": "__new__",
            "chapter_new": "Fake English Worksheet 1",
            "content": "Fake poem stanza metaphor character sketch worksheet.",
        },
        follow_redirects=False,
    )
    client.post(
        "/notebooks/Science/add",
        data={
            "target_subject": "Science",
            "note_date": today,
            "chapter_select": "__new__",
            "chapter_new": "Fake Force Notes",
            "content": "Fake force pressure friction gravity notes.",
        },
        follow_redirects=False,
    )

    # 1. Ask about Monday timetable
    r_tt = client.post("/api/chat", json={"message": "Show Monday timetable"})
    assert r_tt.status_code == 200
    assert "Mathematics" in r_tt.json()["answer"]
    assert "English Literature" in r_tt.json()["answer"]

    # 2. Ask "What did we do in school today?"
    r_today = client.post("/api/chat", json={"message": "What did we do in school today?"})
    assert r_today.status_code == 200
    today_data = r_today.json()
    assert "Fake English Worksheet 1" in today_data["answer"]
    assert any("/notebooks/English%20Literature/view?topic=" in lnk["url"] for lnk in today_data["links"])

    # 3. Ask for "english worksheet" -> returns direct link to the topic
    r_ws = client.post("/api/chat", json={"message": "english worksheet"})
    assert r_ws.status_code == 200
    ws_data = r_ws.json()
    assert "Fake English Worksheet 1" in ws_data["answer"]
    assert any("Fake+English+Worksheet+1" in lnk["url"] for lnk in ws_data["links"])
