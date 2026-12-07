from datetime import date, datetime, timezone
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ClassRoom(Base):
    """Represents a single class/section (multi-class ready via class_id FKs)."""

    __tablename__ = "classrooms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    invite_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id"), nullable=False, index=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="member")  # admin | member

    # Personal track preferences for filtering Prep/Daily/Vault
    second_lang: Mapped[str] = mapped_column(String(32), nullable=False, default="All")
    third_lang: Mapped[str] = mapped_column(String(32), nullable=False, default="All")
    lab_batch: Mapped[str] = mapped_column(String(32), nullable=False, default="All")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    classroom: Mapped["ClassRoom"] = relationship("ClassRoom")

    def matches_track(self, track: str) -> bool:
        if not track or track == "All":
            return True
        if track.startswith("2L:"):
            lang = track.split(":", 1)[1]
            return self.second_lang == "All" or self.second_lang == lang
        if track.startswith("3L:"):
            lang = track.split(":", 1)[1]
            return self.third_lang == "All" or self.third_lang == lang
        if track.startswith("Batch"):
            return self.lab_batch == "All" or self.lab_batch == track
        return True


class TimetableEntry(Base):
    __tablename__ = "timetable_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id"), nullable=False, index=True)
    day_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    period_number: Mapped[int] = mapped_column(Integer, nullable=False)
    subject: Mapped[str] = mapped_column(String(100), nullable=False)
    notes: Mapped[str] = mapped_column(String(200), nullable=False, default="")


class DayOverride(Base):
    __tablename__ = "day_overrides"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id"), nullable=False, index=True)
    target_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="regular")
    note: Mapped[str] = mapped_column(String(300), nullable=False, default="")


class HomeworkItem(Base):
    __tablename__ = "homework_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id"), nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    instructions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    submission_format: Mapped[str] = mapped_column(String(64), nullable=False, default="Classwork Notebook")
    due_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    track: Mapped[str] = mapped_column(String(32), nullable=False, default="All")
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    created_by: Mapped["User"] = relationship("User")


class ReminderItem(Base):
    __tablename__ = "reminder_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id"), nullable=False, index=True)
    target_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="Bring Book")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    details: Mapped[str] = mapped_column(Text, nullable=False, default="")
    track: Mapped[str] = mapped_column(String(32), nullable=False, default="All")
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    created_by: Mapped["User"] = relationship("User")


class TestItem(Base):
    __tablename__ = "test_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id"), nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    test_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    portions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    track: Mapped[str] = mapped_column(String(32), nullable=False, default="All")
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    created_by: Mapped["User"] = relationship("User")


class DailyLogEntry(Base):
    __tablename__ = "daily_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id"), nullable=False, index=True)
    log_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    track: Mapped[str] = mapped_column(String(32), nullable=False, default="All")
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    created_by: Mapped["User"] = relationship("User")


class VaultResource(Base):
    __tablename__ = "vault_resources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id"), nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    chapter: Mapped[str] = mapped_column(String(150), nullable=False, default="")
    resource_type: Mapped[str] = mapped_column(String(50), nullable=False, default="Class Notes")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    external_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    track: Mapped[str] = mapped_column(String(32), nullable=False, default="All")
    resource_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    created_by: Mapped["User"] = relationship("User")
    attachments: Mapped[list["VaultAttachment"]] = relationship(
        "VaultAttachment",
        back_populates="resource",
        cascade="all, delete-orphan",
    )


class VaultAttachment(Base):
    __tablename__ = "vault_attachments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    resource_id: Mapped[int] = mapped_column(ForeignKey("vault_resources.id", ondelete="CASCADE"), nullable=False, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False, default="application/octet-stream")
    file_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    resource: Mapped["VaultResource"] = relationship("VaultResource", back_populates="attachments")


class UserChecklist(Base):
    __tablename__ = "user_checklists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    item_type: Mapped[str] = mapped_column(String(20), nullable=False)  # homework | reminder
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    is_done: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class NotebookStatus(Base):
    __tablename__ = "notebook_statuses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id"), nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(80), nullable=False)
    notebook_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="With Students")
    note: Mapped[str] = mapped_column(String(250), nullable=False, default="")
    updated_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    updated_by: Mapped["User"] = relationship("User")


class LostFoundItem(Base):
    __tablename__ = "lost_found_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id"), nullable=False, index=True)
    item_type: Mapped[str] = mapped_column(String(20), nullable=False, default="Lost")  # Lost | Found
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="Open")  # Open | Resolved
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    created_by: Mapped["User"] = relationship("User")


class SchoolInfoItem(Base):
    __tablename__ = "school_info_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id"), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(50), nullable=False, default="Procedures")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    created_by: Mapped["User"] = relationship("User")
