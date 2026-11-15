"""Write all data back out as a spreadsheet in the same layout as the import file."""

import io

import openpyxl
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bot import codes
from bot.importer import ARTICLE_COLUMN, BOX_COLUMN, DEFAULT_SHEET, FIRST_ROW
from bot.models import Article, BoxAssignment


async def export_workbook(db: AsyncSession) -> tuple[bytes, int]:
    rows = (
        await db.execute(
            select(BoxAssignment.box_label, Article.article_code).join(
                Article, Article.id == BoxAssignment.article_id
            )
        )
    ).all()
    rows.sort(key=lambda r: (codes.natural_key(r[0]), r[1]))
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = DEFAULT_SHEET
    sheet.cell(FIRST_ROW - 1, BOX_COLUMN, "коробка")
    sheet.cell(FIRST_ROW - 1, ARTICLE_COLUMN, "артикул")
    for index, (box, article) in enumerate(rows, start=FIRST_ROW):
        sheet.cell(index, BOX_COLUMN, int(box) if box.isascii() and box.isdigit() else box)
        sheet.cell(index, ARTICLE_COLUMN, article if article.startswith("0") else int(article))
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue(), len(rows)
