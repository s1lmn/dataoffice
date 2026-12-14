"""Exports are immutable derivatives of a snapshot, never live database queries."""

import csv
import os
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import db

LABELS = {
    "code": "Номер",
    "day": "Дата",
    "product": "Товар",
    "party": "Контрагент",
    "currency": "Валюта",
    "gross": "Поступления",
    "refunds": "Возвраты",
    "net": "Выручка",
    "cost": "Себестоимость",
    "fee": "Комиссия",
    "recorded": "Комиссия банка",
    "tax": "Налог (оценка)",
    "profit": "Результат",
    "status": "Статус",
    "source": "Источник",
    "id": "ID строки",
    "count": "Заказы",
    "margin": "Маржа (%)",
    "exceptions": "Исключения",
    "direction": "Вид",
    "amount": "Сумма",
    "order": "Заказ",
    "reason": "Причина",
    "name": "Файл",
    "hash": "SHA-256",
    "batch": "Пакет",
    "sheet": "Лист",
    "line": "Строка",
}
NUMERIC = {"gross", "refunds", "net", "cost", "fee", "recorded", "tax", "profit", "margin", "amount"}
DETAIL = [
    "code",
    "day",
    "product",
    "party",
    "currency",
    "gross",
    "refunds",
    "net",
    "cost",
    "fee",
    "recorded",
    "tax",
    "profit",
    "status",
    "source",
    "id",
]


def safe(value):
    if isinstance(value, str) and (
        value.lstrip(" \ufeff\t\r\n\u00a0").startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))
        or value.startswith(("\t", "\r", "\n"))
    ):
        return "'" + value
    return value


def summary_cells(snapshot):
    rows = [["DataOffice", snapshot["id"]]]
    for k, v in snapshot["result"]["summary"].items():
        rows.append([LABELS[k], "—" if v is None else Decimal(v) if k in NUMERIC else v])
    rows += [["Правила", snapshot["inputs"]["rules"]], ["Хеш данных", snapshot["inputs"]["result_hash"]]]
    rows.extend([[key, safe(value)] for key, value in snapshot["options"].items()])
    return rows


def decorate(ws):
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    ws.sheet_view.showGridLines = False
    for cells in ws.columns:
        width = min(66, max(len(str(cell.value)) for cell in cells) + 4)
        ws.column_dimensions[get_column_letter(cells[0].column)].width = max(15, width)
        for c in cells:
            if c.row == 1:
                c.font = Font(name="Calibri", color="FFFFFF", bold=True)
                c.fill = PatternFill("solid", fgColor="153F47")
            elif c.row % 2 == 0:
                c.fill = PatternFill("solid", fgColor="E9F5F5")
            c.alignment = Alignment(vertical="center")
            if isinstance(c.value, Decimal):
                c.number_format = "#,##0.00;[Red](#,##0.00);0.00"
    ws.row_dimensions[1].height = 25


def workbook(snapshot, path):
    book = Workbook()
    ws = book.active
    ws.title = "Итоги"
    for row in summary_cells(snapshot):
        ws.append(row)
    decorate(ws)
    for name, key, keys in [
        ("Заказы", "entries", DETAIL),
        (
            "Операции",
            "transactions",
            ["order", "code", "day", "direction", "currency", "amount", "fee", "source", "id"],
        ),
        ("Исключения", "exceptions", ["code", "status", "reason", "source", "id"]),
        ("Источники", "sources", ["name", "sheet", "line", "id", "hash", "batch"]),
    ]:
        ws = book.create_sheet(name)
        ws.append([LABELS[k] for k in keys])
        for entry in snapshot["result"][key]:
            ws.append([Decimal(entry[k]) if k in NUMERIC else safe(entry[k]) for k in keys])
        decorate(ws)
    book.save(path)


def export(snapshot, fmt, actor):
    key = snapshot["id"] + "." + fmt
    target = db.ROOT / "exports" / key
    if not target.exists():
        tmp = target.with_suffix(".part")
        if fmt == "xlsx":
            workbook(snapshot, tmp)
        else:
            with tmp.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream, delimiter=";", quoting=csv.QUOTE_ALL)
                writer.writerow([LABELS[k] for k in DETAIL])
                for row in snapshot["result"]["entries"]:
                    writer.writerow([safe(row[k]) for k in DETAIL])
        os.replace(tmp, target)
    with db.tx() as c:
        db.log(c, actor, "export", key)
    return {"file": key, "sha256": db.digest(Path(target).read_bytes())}


def registry(actor):
    """Export the normalized supplier price list and its open exceptions independent of sales."""
    import sqlalchemy as sa
    from openpyxl.cell import WriteOnlyCell

    with db.engine.connect() as c:
        rows = db.many(
            c,
            sa.select(
                db.records.c.code,
                db.records.c.day,
                db.records.c.product,
                db.records.c.party,
                db.records.c.currency,
                db.records.c.amount,
                db.files.c.name,
                db.rows.c.sheet,
                db.rows.c.line,
                db.rows.c.id,
                db.batches.c.id.label("batch"),
                db.files.c.id.label("hash"),
                db.issues.c.errors,
                db.issues.c.resolved,
            )
            .select_from(db.rows)
            .join(db.batches)
            .join(db.files)
            .outerjoin(db.records, db.records.c.source == db.rows.c.id)
            .outerjoin(db.issues, db.issues.c.source == db.rows.c.id)
            .where(db.batches.c.kind == "catalog")
            .order_by(db.files.c.id, db.rows.c.line),
        )
    key = db.digest([db.VERSION, rows, "price-list"]) + ".xlsx"
    target = db.ROOT / "exports" / key
    if not target.exists():
        book = Workbook(write_only=True)
        main, problems = book.create_sheet("Прайс"), book.create_sheet("Исключения")
        link = ["name", "sheet", "line", "id", "batch", "hash"]
        detail = ["code", "day", "product", "party", "currency", "amount"]
        for ws, header in [(main, detail + link), (problems, ["reason"] + link)]:
            ws.freeze_panes = "B2"
            cells = []
            for i, k in enumerate(header, 1):
                ws.column_dimensions[get_column_letter(i)].width = (
                    36 if k in ("product", "reason") else 19
                )
                cell = WriteOnlyCell(ws, value=LABELS[k])
                cell.fill = PatternFill("solid", fgColor="153F47")
                cell.font = Font(color="FFFFFF", bold=True)
                cells.append(cell)
            ws.append(cells)
        for row in rows:
            if row["errors"] and not row["resolved"]:
                reason = "; ".join(f"{k}: {v}" for k, v in row["errors"].items())
                problems.append([safe(reason)] + [safe(row[k]) for k in link])
            else:
                main.append([safe(row[k]) for k in detail + link])
        tmp = target.with_suffix(".part")
        book.save(tmp)
        os.replace(tmp, target)
    with db.tx() as c:
        db.log(c, actor, "registry", key)
    return {"file": key, "sha256": db.digest(target.read_bytes())}
