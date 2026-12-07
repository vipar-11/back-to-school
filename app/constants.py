"""Shared domain constants (no real school/student data)."""

SUBJECTS = [
    "Mathematics",
    "Science",
    "Social Studies",
    "English Literature",
    "English Language",
    "Second Language",
    "Third Language",
    "Computer Science",
    "General / Activity",
]

SECOND_LANGUAGES = [
    "All",
    "Tamil",
    "Hindi",
    "Sanskrit",
    "French",
]

THIRD_LANGUAGES = [
    "All",
    "Hindi",
    "Sanskrit",
    "Tamil",
    "French",
    "None",
]

LAB_BATCHES = [
    "All",
    "Batch 1",
    "Batch 2",
]

TRACK_OPTIONS = [
    "All",
    "2L:Tamil",
    "2L:Hindi",
    "2L:Sanskrit",
    "2L:French",
    "3L:Hindi",
    "3L:Sanskrit",
    "3L:Tamil",
    "3L:French",
    "Batch 1",
    "Batch 2",
]

SUBMISSION_FORMATS = [
    "Classwork Notebook",
    "Homework Notebook",
    "A4 Sheet",
    "Textbook",
    "Lab Record",
    "Worksheet",
    "Online Portal",
    "Other",
]

REMINDER_CATEGORIES = [
    "Bring Book",
    "Bring Supplies",
    "Uniform",
    "Submission",
    "General",
]

RESOURCE_TYPES = [
    "Class Notes",
    "Textbook Markings",
    "Worksheet",
    "Exam Portions",
    "Past Paper",
    "Reference Link",
]

NOTEBOOK_STATUSES = [
    "With Students",
    "Submitted to Teacher",
    "In Class Cupboard",
]

SCHOOL_INFO_CATEGORIES = [
    "Portal & Fees",
    "Timings",
    "Procedures",
    "Books & Uniform",
    "Contacts",
]

DAY_TYPES = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday 1",
    "Saturday 3",
    "Altered",
]

DAY_OVERRIDE_STATUSES = [
    ("regular", "Regular School Day"),
    ("holiday", "Holiday / School Closed"),
    ("half_day", "Half Day"),
    ("saturday_1", "1st Saturday Timetable"),
    ("saturday_3", "3rd Saturday Timetable"),
    ("altered", "Altered Timetable"),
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
