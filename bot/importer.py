"""Excel import: column B = box, column C = full eight-digit article, from row 3, sheet «Лист2».

Article numbers stay text; nothing is guessed or repaired. Bad cells are reported, never fixed.
Safe to run repeatedly: a pair that is already stored is skipped.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot import codes, services
from bot.models import Article, BoxAssignment

log = logging.getLogger("puma_bot")

DEFAULT_SHEET = "Лист2"
FIRST_ROW = 3
BOX_COLUMN = 2  # B
ARTICLE_COLUMN = 3  # C


@dataclass
class Report:
    rows: list[tuple[int, str, str]] = field(default_factory=list)  # (line, box, article)
    problems: list[dict] = field(default_factory=list)


def _blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def read_workbook(path: Path, sheet: str = DEFAULT_SHEET) -> Report:
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if sheet not in workbook.sheetnames:
        raise ValueError(f"Sheet {sheet!r} not found. Available: {workbook.sheetnames}")
    report = Report()
    for line, cells in enumerate(
        workbook[sheet].iter_rows(min_row=FIRST_ROW, values_only=True), FIRST_ROW
    ):
        box_raw = cells[BOX_COLUMN - 1] if len(cells) >= BOX_COLUMN else None
        art_raw = cells[ARTICLE_COLUMN - 1] if len(cells) >= ARTICLE_COLUMN else None
        if _blank(box_raw) and _blank(art_raw):
            continue
        box = article = None
        # Floats are rejected on purpose: a number that went through floating point may have lost
        # digits, and identifiers must never be repaired by guessing.
        if isinstance(box_raw, int) and not isinstance(box_raw, bool) and box_raw > 0:
            box = str(box_raw)
        elif isinstance(box_raw, str):
            box = codes.normalize_box(box_raw)
        if isinstance(art_raw, int) and not isinstance(art_raw, bool):
            article = codes.normalize_article(str(art_raw))
        elif isinstance(art_raw, str):
            article = codes.normalize_article(art_raw)
        if box is None or article is None:
            report.problems.append({"row": line, "box": repr(box_raw), "article": repr(art_raw)})
        else:
            report.rows.append((line, box, article))
    workbook.close()
    return report


async def import_rows(db: AsyncSession, rows: list[tuple[int, str, str]], source: str) -> dict:
    """Write rows in ONE transaction."""
    existing = {
        (a.article_code, b.box_label)
        for a, b in await db.execute(
            select(Article, BoxAssignment).join(
                BoxAssignment, BoxAssignment.article_id == Article.id
            )
        )
    }
    created = added = already = 0
    try:
        for _, box, code in rows:
            if (code, box) in existing:
                already += 1
                continue
            article, is_new = await services._get_or_create_article(db, code)
            created += is_new
            db.add(BoxAssignment(article_id=article.id, box_label=box, source=source))
            await db.flush()
            existing.add((code, box))
            added += 1
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return {"articles_created": created, "assignments_added": added, "already_present": already}


async def import_file(factory: async_sessionmaker, path: Path) -> dict:
    report = await asyncio.to_thread(read_workbook, path)
    async with factory() as db:
        result = await import_rows(db, report.rows, "excel")
    result["problems"] = report.problems
    return result


async def seed_if_empty(factory: async_sessionmaker, path: Path) -> None:
    """First start only: load the store's Excel into an empty database."""
    async with factory() as db:
        if await services.count_articles(db):
            return
    if not path.exists():
        log.warning("Database is empty and %s was not found: nothing to import", path)
        return
    result = await import_file(factory, path)
    log.info("Imported %s: %s", path.name, {k: v for k, v in result.items() if k != "problems"})
    if result["problems"]:
        log.warning("Rows skipped because the cell was not valid: %s", result["problems"][:10])
