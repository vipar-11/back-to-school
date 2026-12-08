"""Shared domain constants (no real school/student data)."""

POST_CATEGORIES = [
    "Homework",
    "Reminder / Bring",
    "Notes / Worksheet",
    "Test / Exam",
    "Daily Recap",
    "School Info",
]

SUBJECTS = [
    "General",
    "Mathematics",
    "Science",
    "Social Studies",
    "English Literature",
    "English Language",
    "Second Language",
    "Third Language",
    "Computer Science",
]

# Supported upload extensions (images, PDFs, MS Office, text, common docs)
ALLOWED_EXTENSIONS = {
    # Text & Markdown
    ".txt", ".md", ".csv", ".rtf", ".json", ".log",
    # Images
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp",
    # PDF
    ".pdf",
    # MS Office & OpenDocument
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp",
}

TEXT_PREVIEW_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".log"}
IMAGE_PREVIEW_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
