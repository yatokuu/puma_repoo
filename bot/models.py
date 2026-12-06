"""Data model for ONE store: articles -> box assignments. No quantities, no sizes."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    """A person who got in (entered the access code, or is listed in OWNER_IDS)."""

    __tablename__ = "users"

    telegram_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(10), default="staff")  # staff | owner
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AddBatch(Base):
    """One 'add articles to a box' save, so that exact save can be undone."""

    __tablename__ = "add_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.telegram_id"))
    box_label: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class Article(Base):
    __tablename__ = "articles"
    __table_args__ = (Index("ix_articles_short", "short_code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    article_code: Mapped[str] = mapped_column(String(18), unique=True)  # text: 8 or 5 digits, or 5 digits_name
    short_code: Mapped[str] = mapped_column(String(5))  # last five digits (first five if named); NOT unique
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    boxes: Mapped[list["BoxAssignment"]] = relationship(back_populates="article")


class BoxAssignment(Base):
    __tablename__ = "box_assignments"
    __table_args__ = (
        UniqueConstraint("article_id", "box_label"),
        Index("ix_assignments_box", "box_label"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"))
    box_label: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(40), default="bot")  # bot | excel | restore
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("add_batches.id"), default=None)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.telegram_id"), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    article: Mapped[Article] = relationship(back_populates="boxes")


class AuditEvent(Base):
    """Every removal keeps a snapshot here, so an owner can restore it."""

    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.telegram_id"))
    action: Mapped[str] = mapped_column(String(10))  # remove | undo
    article_code: Mapped[str] = mapped_column(String(18))
    box_label: Mapped[str] = mapped_column(String(20))
    batch_id: Mapped[str | None] = mapped_column(String(36), default=None)
    restored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
