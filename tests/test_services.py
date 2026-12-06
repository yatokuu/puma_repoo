from datetime import timedelta
from pathlib import Path

import openpyxl
import pytest

from bot import codes, exporter, importer, services

DATA = Path(__file__).parent.parent / "data" / "sklad.xlsx"


def test_parse_articles():
    valid, invalid = codes.parse_articles("52660301\n68823901, 5266 0301;12345\nabc\n123")
    assert valid == ["52660301", "68823901", "12345"]
    assert invalid == ["abc", "123"]
    assert codes.parse_articles("74202 ; 90801") == (["74202", "90801"], [])
    assert codes.parse_articles("52660301 68823901") == (["52660301", "68823901"], [])


def test_classify_and_boxes():
    assert codes.classify_query("60301") == ("short", "60301")
    assert codes.classify_query("5266-0301") == ("full", "52660301")
    with pytest.raises(codes.InvalidQuery):
        codes.classify_query("123")
    assert codes.normalize_box(" 12a ") == "12A"
    assert codes.normalize_box("x" * 21) is None
    assert codes.normalize_box("  ряд 3   кор 12 ") == "РЯД 3 КОР 12"
    assert sorted(["10", "2", "A"], key=codes.natural_key) == ["2", "10", "A"]
    names = ["РЯД 2 КОР 10", "РЯД 2 КОР 9", "ЗАЛ КОР 1", "5"]
    assert sorted(names, key=codes.natural_key) == ["5", "ЗАЛ КОР 1", "РЯД 2 КОР 9", "РЯД 2 КОР 10"]


async def test_add_search_and_duplicates(db):
    r = await services.add_to_box(db, 1, ["52660301", "52660301", "52760301"], "32")
    assert (r.assignments_added, r.articles_created, r.box_created) == (2, 2, True)
    again = await services.add_to_box(db, 1, ["52660301"], "32")
    assert again.assignments_added == 0 and again.already_assigned == 1 and again.batch_id is None
    kind, hits = await services.search(db, "60301")  # last five digits, both articles end in 60301
    assert kind == "short" and [h.article_code for h in hits] == ["52660301", "52760301"]
    _, full = await services.search(db, "52760301")
    assert full[0].boxes == ["32"]


async def test_article_in_two_boxes(db):
    await services.add_to_box(db, 1, ["52658101"], "5")
    await services.add_to_box(db, 1, ["52658101"], "1")
    _, hits = await services.search(db, "58101")
    assert hits[0].boxes == ["1", "5"]


async def test_bad_input_changes_nothing(db):
    with pytest.raises(services.DomainError):
        await services.add_to_box(db, 1, ["123"], "7")
    with pytest.raises(services.DomainError):
        await services.add_to_box(db, 1, ["52660301"], "bad box!")
    assert await services.count_articles(db) == 0


async def test_undo_rules(db):
    r = await services.add_to_box(db, 1, ["11111111", "22222222"], "9")
    win = timedelta(minutes=15)
    with pytest.raises(services.DomainError):  # another staff member may not undo it
        await services.undo_batch(db, 2, False, r.batch_id, win)
    undone = await services.undo_batch(db, 1, False, r.batch_id, win)
    assert undone.removed_assignments == 2 and await services.count_articles(db) == 0
    with pytest.raises(services.DomainError):
        await services.undo_batch(db, 1, False, r.batch_id, win)  # already undone
    r2 = await services.add_to_box(db, 1, ["33333333"], "9")
    with pytest.raises(services.DomainError):  # window already over
        await services.undo_batch(db, 1, False, r2.batch_id, timedelta(seconds=-1))
    await services.undo_batch(db, 2, True, r2.batch_id, timedelta(seconds=-1))  # owner: any time


async def test_remove_and_restore(db):
    await services.add_to_box(db, 1, ["44444444"], "3")
    removed = await services.remove_location(db, 2, "44444444", "3")
    assert await services.count_articles(db) == 0
    with pytest.raises(services.DomainError):
        await services.remove_location(db, 2, "44444444", "3")
    assert await services.restore_removed(db, 2, removed.audit_id) == ("44444444", "3")
    _, hits = await services.search(db, "44444444")
    assert hits[0].boxes == ["3"]
    with pytest.raises(services.DomainError):
        await services.restore_removed(db, 2, removed.audit_id)


async def test_check_articles_and_boxes(db):
    await services.add_to_box(db, 1, ["55555555"], "8")
    unknown, present = await services.check_articles(db, ["55555555", "66666666"], "8")
    assert unknown == ["66666666"] and present == ["55555555"]
    assert services.next_box_label(await services.list_boxes(db)) == "9"
    assert await services.recent_boxes(db, 1) == ["8"]


async def test_import_real_excel_and_roundtrip(factory, db, tmp_path):
    result = await importer.import_file(factory, DATA)
    assert result["problems"] == []
    assert result["assignments_added"] == 521 and result["articles_created"] == 469
    again = await importer.import_file(factory, DATA)  # running it twice changes nothing
    assert again["assignments_added"] == 0 and again["already_present"] == 521
    assert len(await services.list_boxes(db)) == 260
    data, records = await exporter.export_workbook(db)
    assert records == 521
    out = tmp_path / "out.xlsx"
    out.write_bytes(data)
    sheet = openpyxl.load_workbook(out)["Лист2"]
    pairs = {(str(sheet.cell(r, 2).value), str(sheet.cell(r, 3).value)) for r in range(3, 524)}
    assert len(pairs) == 521
    src = importer.read_workbook(DATA)
    assert pairs == {(box, art) for _, box, art in src.rows}


def test_place_names_read_naturally():
    from bot import text

    assert text.place_name("ЗАЛ КОР 3") == "Зал_Склад коробка 3"
    assert text.place_name("ЗАЛ СТ1 ПОЛКА 2") == "Зал_Склад стеллаж 1 полка 2"
    assert text.place_name("РЯД 3 КОР 22") == "Склад 3 ряд коробка 22"
    assert text.place_name("РЯД 1 СТЕНКА 7") == "Склад 1 ряд стенка 7"
    assert text.place_name("32") == "32"


def test_named_articles_are_told_apart_from_the_plain_number():
    assert codes.normalize_article("87305_Брюки") == "87305_брюки"
    assert codes.classify_query("87305_ШОРТЫ") == ("full", "87305_шорты")
    assert codes.classify_query("87305") == ("short", "87305")
    assert codes.short_code("87305_брюки") == "87305"
    assert codes.short_code("52660301") == "60301"
    assert codes.normalize_article("87305_123") == "87305123"  # no letter: just separators
    assert codes.parse_articles("87305\n87305_брюки, bad_name") == (
        ["87305", "87305_брюки"],
        ["bad_name"],
    )


async def test_one_number_two_garments(db):
    await services.add_to_box(db, 1, ["87305", "87305_брюки", "87305_шорты"], "7")
    kind, hits = await services.search(db, "87305")
    assert kind == "short" and [h.article_code for h in hits] == ["87305", "87305_брюки", "87305_шорты"]
    _, one = await services.search(db, "87305_шорты")
    assert [h.article_code for h in one] == ["87305_шорты"]
    hit = await services.get_article(db, "87305")
    assert hit is not None and hit.article_code == "87305" and hit.boxes == ["7"]
    assert await services.get_article(db, "00000") is None
