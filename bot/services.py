"""Business operations. Every function takes an open AsyncSession and commits its own work."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from bot import codes
from bot.models import AddBatch, Article, AuditEvent, BoxAssignment, User

MAX_BATCH = 100
MAX_SEARCH_RESULTS = 50


class DomainError(Exception):
    """An expected problem with a message that can be shown to the person as it is."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class ArticleHit:
    article_code: str
    boxes: list[str]


@dataclass(frozen=True)
class AddResult:
    box: str
    box_created: bool
    articles_created: int
    assignments_added: int
    already_assigned: int
    batch_id: str | None  # None when nothing new was added, so there is nothing to undo


@dataclass(frozen=True)
class RemoveResult:
    article_code: str
    box: str
    audit_id: str


@dataclass(frozen=True)
class UndoResult:
    box: str
    removed_assignments: int


def _aware(moment: datetime) -> datetime:
    return moment.astimezone(UTC) if moment.tzinfo else moment.replace(tzinfo=UTC)


# ------------------------------------------------------------------ people


async def get_user(db: AsyncSession, telegram_id: int) -> User | None:
    return await db.get(User, telegram_id)


async def upsert_user(db: AsyncSession, telegram_id: int, name: str, role: str) -> User:
    """Create the person, or refresh their name/role. A blocked person stays blocked."""
    user = await db.get(User, telegram_id)
    if user is None:
        user = User(telegram_id=telegram_id, name=name, role=role)
        db.add(user)
    else:
        user.name = name or user.name
        if role == "owner":
            user.role = "owner"
    await db.commit()
    return user


async def list_users(db: AsyncSession) -> list[User]:
    return list(await db.scalars(select(User).order_by(User.role.desc(), User.created_at)))


async def toggle_user(db: AsyncSession, telegram_id: int) -> User | None:
    user = await db.get(User, telegram_id)
    if user is None or user.role == "owner":
        return None
    user.active = not user.active
    await db.commit()
    return user


async def owner_ids(db: AsyncSession) -> list[int]:
    return list(
        await db.scalars(
            select(User.telegram_id).where(User.role == "owner", User.active.is_(True))
        )
    )


# ------------------------------------------------------------------ reading


async def search(db: AsyncSession, raw_query: str) -> tuple[codes.QueryKind, list[ArticleHit]]:
    """Exact lookups only: the stored last five digits, or the full article."""
    try:
        kind, digits = codes.classify_query(raw_query)
    except codes.InvalidQuery:
        raise DomainError("Введите 5 или 8 цифр артикула, или артикул вида 87305_брюки.") from None
    column = Article.short_code if kind == "short" else Article.article_code
    stmt = (
        select(Article)
        .where(column == digits)
        .options(selectinload(Article.boxes))
        .order_by(Article.article_code)
        .limit(MAX_SEARCH_RESULTS)
    )
    hits = [
        ArticleHit(a.article_code, sorted({b.box_label for b in a.boxes}, key=codes.natural_key))
        for a in await db.scalars(stmt)
    ]
    return kind, hits


async def get_article(db: AsyncSession, article_code: str) -> ArticleHit | None:
    """One article by its exact code (for a tap in the list of articles that share a number)."""
    a = await db.scalar(
        select(Article).where(Article.article_code == article_code).options(selectinload(Article.boxes))
    )
    if a is None:
        return None
    return ArticleHit(a.article_code, sorted({b.box_label for b in a.boxes}, key=codes.natural_key))


async def list_boxes(db: AsyncSession) -> list[tuple[str, int]]:
    rows = (
        await db.execute(
            select(BoxAssignment.box_label, func.count()).group_by(BoxAssignment.box_label)
        )
    ).all()
    return sorted(((label, count) for label, count in rows), key=lambda r: codes.natural_key(r[0]))


async def box_articles(db: AsyncSession, label: str) -> list[str]:
    stmt = (
        select(Article.article_code)
        .join(BoxAssignment, BoxAssignment.article_id == Article.id)
        .where(BoxAssignment.box_label == label)
        .order_by(Article.article_code)
    )
    return list(await db.scalars(stmt))


async def count_articles(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(Article)) or 0


def next_box_label(boxes: list[tuple[str, int]]) -> str:
    """Next plain number, or "" when every place has a text name (nothing sensible to suggest)."""
    numbers = [int(label) for label, _ in boxes if label.isascii() and label.isdigit()]
    if boxes and not numbers:
        return ""
    return str((max(numbers) if numbers else 0) + 1)


async def recent_boxes(db: AsyncSession, telegram_id: int, limit: int = 5) -> list[str]:
    """Boxes this person saved to most recently (newest first, no repeats)."""
    rows = await db.scalars(
        select(AddBatch.box_label)
        .where(AddBatch.user_id == telegram_id, AddBatch.undone_at.is_(None))
        .order_by(AddBatch.created_at.desc())
        .limit(40)
    )
    seen: list[str] = []
    for label in rows:
        if label not in seen:
            seen.append(label)
    return seen[:limit]


async def check_articles(db: AsyncSession, articles: list[str], box: str | None):
    """Before saving: which articles are new to the catalog (often a typo) and which are already
    in the chosen box (they will be skipped)."""
    known = set(
        await db.scalars(select(Article.article_code).where(Article.article_code.in_(articles)))
    )
    unknown = [a for a in articles if a not in known]
    present: list[str] = []
    if box:
        present = list(
            await db.scalars(
                select(Article.article_code)
                .join(BoxAssignment, BoxAssignment.article_id == Article.id)
                .where(BoxAssignment.box_label == box, Article.article_code.in_(articles))
                .order_by(Article.article_code)
            )
        )
    return unknown, present


# ------------------------------------------------------------------ writing


async def _get_or_create_article(db: AsyncSession, article_code: str) -> tuple[Article, bool]:
    stmt = select(Article).where(Article.article_code == article_code)
    article = await db.scalar(stmt)
    if article:
        return article, False
    candidate = Article(article_code=article_code, short_code=codes.short_code(article_code))
    try:
        async with db.begin_nested():  # savepoint: a concurrent insert must not abort the batch
            db.add(candidate)
            await db.flush()
        return candidate, True
    except IntegrityError:
        return (await db.scalars(stmt)).one(), False


async def add_to_box(
    db: AsyncSession, user_id: int | None, articles: list[str], raw_box: str, source: str = "bot"
) -> AddResult:
    """Put articles (already 8-digit text) into one box. An article already there is reported,
    never duplicated. A save that adds something is a batch, so that exact save can be undone."""
    box = codes.normalize_box(raw_box)
    if box is None:
        raise DomainError("Название места: до 20 знаков, буквы, цифры, пробел или дефис.")
    valid = list(dict.fromkeys(articles))
    if not valid or any(codes.normalize_article(a) != a for a in valid):
        raise DomainError("Артикул: 5 цифр (или 8), либо 5 цифр с названием: 87305_брюки.")
    if len(valid) > MAX_BATCH:
        raise DomainError(f"Не больше {MAX_BATCH} артикулов за раз.")

    box_exists = (
        await db.scalar(select(BoxAssignment.id).where(BoxAssignment.box_label == box).limit(1))
    ) is not None
    created = added = already = 0
    batch: AddBatch | None = None
    try:
        if user_id:
            batch = AddBatch(user_id=user_id, box_label=box)
            db.add(batch)
            await db.flush()
        for code in valid:
            article, is_new = await _get_or_create_article(db, code)
            created += is_new
            present = await db.scalar(
                select(BoxAssignment.id).where(
                    BoxAssignment.article_id == article.id, BoxAssignment.box_label == box
                )
            )
            if present:
                already += 1
                continue
            try:
                async with db.begin_nested():
                    db.add(
                        BoxAssignment(
                            article_id=article.id,
                            box_label=box,
                            source=source,
                            created_by=user_id,
                            batch_id=batch.id if batch else None,
                        )
                    )
                    await db.flush()
                added += 1
            except IntegrityError:  # an identical save landed first: already there
                already += 1
        if batch is not None and added == 0:
            await db.delete(batch)  # nothing new was saved, so there is nothing to undo
            batch = None
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return AddResult(
        box, not box_exists and added > 0, created, added, already, batch.id if batch else None
    )


async def remove_location(
    db: AsyncSession, actor_id: int, article_code: str, box: str
) -> RemoveResult:
    """Take one article out of one box. A snapshot stays in the audit log so an owner can restore
    it. If it was the article's last box, the article leaves the catalog as well."""
    row = (
        await db.execute(
            select(BoxAssignment, Article)
            .join(Article, Article.id == BoxAssignment.article_id)
            .where(Article.article_code == article_code, BoxAssignment.box_label == box)
        )
    ).first()
    if row is None:
        raise DomainError("Такой записи уже нет.")
    assignment, article = row
    try:
        await db.delete(assignment)
        await db.flush()
        left = await db.scalar(
            select(func.count())
            .select_from(BoxAssignment)
            .where(BoxAssignment.article_id == article.id)
        )
        if left == 0:
            await db.delete(article)
        audit = AuditEvent(
            user_id=actor_id, action="remove", article_code=article_code, box_label=box
        )
        db.add(audit)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return RemoveResult(article_code, box, audit.id)


async def undo_batch(
    db: AsyncSession, actor_id: int, is_owner: bool, batch_id: str, window: timedelta
) -> UndoResult:
    """Undo exactly one earlier save. The saver may do it within the window; an owner any time.
    Removes what that save added (and articles that exist only because of it)."""
    batch = await db.get(AddBatch, batch_id)
    if batch is None or (not is_owner and batch.user_id != actor_id):
        raise DomainError("Запись не найдена.")
    if batch.undone_at is not None:
        raise DomainError("Это уже отменено.")
    now = datetime.now(UTC)
    if not is_owner and now - _aware(batch.created_at) > window:
        raise DomainError("Время для отмены прошло. Попросите владельца.")
    try:
        rows = (
            await db.execute(
                select(BoxAssignment, Article)
                .join(Article, Article.id == BoxAssignment.article_id)
                .where(BoxAssignment.batch_id == batch.id)
            )
        ).all()
        for assignment, article in rows:
            db.add(
                AuditEvent(
                    user_id=actor_id,
                    action="undo",
                    article_code=article.article_code,
                    box_label=assignment.box_label,
                    batch_id=batch.id,
                )
            )
            await db.delete(assignment)
        await db.flush()
        for _, article in rows:
            left = await db.scalar(
                select(func.count())
                .select_from(BoxAssignment)
                .where(BoxAssignment.article_id == article.id)
            )
            if left == 0:
                await db.delete(article)
        batch.undone_at = now
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return UndoResult(batch.box_label, len(rows))


async def restore_removed(db: AsyncSession, actor_id: int, audit_id: str) -> tuple[str, str]:
    """Owner action: put back what a removal took out. Returns (article_code, box)."""
    event = await db.get(AuditEvent, audit_id)
    if event is None:
        raise DomainError("Запись не найдена.")
    if event.restored_at is not None:
        raise DomainError("Это уже восстановлено.")
    try:
        article, _ = await _get_or_create_article(db, event.article_code)
        present = await db.scalar(
            select(BoxAssignment.id).where(
                BoxAssignment.article_id == article.id, BoxAssignment.box_label == event.box_label
            )
        )
        if not present:
            db.add(
                BoxAssignment(
                    article_id=article.id,
                    box_label=event.box_label,
                    source="restore",
                    created_by=actor_id,
                )
            )
        event.restored_at = datetime.now(UTC)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return event.article_code, event.box_label


def window(minutes: int) -> timedelta:
    return timedelta(minutes=minutes)
