"""Generate a fixed, non-personal benchmark. The importer never reads the reference file."""

from __future__ import annotations

import csv
import io
import json
import random
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

VENDORS = ["North Mill", "Polar Loom", "Alpine Works", "Juniper Bay", "Sunrise Studio"]
PRODUCTS = ["Планнер А5", "Графитовый карандаш", "Альбом для эскизов", "Набор маркеров", "Папка А4"]


def write_csv(path, rows, delimiter=";"):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        csv.writer(file, delimiter=delimiter).writerows(rows)


def write_xlsx(path, rows):
    book = Workbook()
    book.active.title = "Прайс"
    book.properties.created = datetime(2026, 12, 1)
    for row in rows:
        book.active.append(row)
    buf = io.BytesIO()
    book.save(buf)
    # Remove ZIP timestamps and the wall-clock core.xml timestamp.
    with zipfile.ZipFile(buf) as z, zipfile.ZipFile(path, "w") as out:
        import re

        for name in z.namelist():
            payload = z.read(name)
            if name == "docProps/core.xml":
                payload = re.sub(
                    rb"(<dcterms:modified[^>]*>).*?(</dcterms:modified>)",
                    rb"\g<1>2026-12-01T00:00:00Z\2",
                    payload,
                )
            out.writestr(zipfile.ZipInfo(name), payload, compress_type=zipfile.ZIP_DEFLATED)


def suppliers(root):
    for i in range(20):
        sheet = [
            ["Артикул", "Дата", "Валюта", "Цена", "Товар", "Поставщик"]
            if i % 3
            else ["code", "date", "ccy", "price", "product", "party"]
        ]
        for n in range(1, 501):
            code = f"V{i + 1:02}-{n:04}"
            day = date(2026, 12, (n % 9) + 1).strftime(["%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"][i % 3])
            price = str(Decimal(100 + n) + Decimal("0.50")).replace(".", "," if i % 2 else ".")
            item = [
                code,
                day,
                ["RUB", "₽", "руб."][n % 3],
                price,
                f"  {PRODUCTS[n % 5]}  ",
                VENDORS[i % 5],
            ]
            if n == 33:
                item[1] = "31.11.2026"
            if n == 109:
                item[3] = "-18,00"
            if n == 217:
                item[0] = f"V{i + 1:02}-0216"
            if n == 451:
                item[5] = ""
            if n == 452:
                item[0] = "bad code!"
            sheet.append(item)
        if i % 2:
            write_xlsx(root / f"vendor_{i + 1:02}.xlsx", sheet)
        else:
            write_csv(root / f"vendor_{i + 1:02}.csv", sheet, "," if i % 4 else ";")


def finance(root):
    orders = [["Код", "Дата", "Валюта", "Сумма", "Себестоимость", "Товар", "Контрагент"]]
    bank = [["id", "date", "ccy", "amount", "fee", "order_id", "type"]]
    truth = {}
    rng = random.Random(20261214)
    for n in range(1, 501):
        code = f"SO-{n:04}"
        amount = Decimal(700 + (n * 73 % 4300)) + Decimal(".50")
        day = date(2026, 11, 15) + timedelta(days=n % 28 if n <= 28 else rng.randrange(28))
        cost = (amount * Decimal(".58")).quantize(Decimal(".01"))
        orders.append([code, day.isoformat(), "RUB", amount, cost, PRODUCTS[n % 5], VENDORS[n % 5]])
        state = (
            "matched" if n <= 480 else "partial" if n <= 490 else "ambiguous" if n <= 495 else "unmatched"
        )
        payment = amount if state != "partial" else Decimal("200.00")
        refund = Decimal("300.00") if 471 <= n <= 480 else Decimal("0.00")
        transfers = [(payment, "payment")]
        if 431 <= n <= 470:
            transfers = [(Decimal(500), "payment"), (amount - 500, "payment")]
        elif refund:
            transfers.append((refund, "refund"))
        tx_ids, fees = [], Decimal(0)
        for value, kind in transfers:
            fee = (value * Decimal(".025")).quantize(Decimal(".01")) if kind == "payment" else 0
            fees += fee
            tx_id = f"P-{len(bank):04}"
            tx_day = day + timedelta(days=12 if state == "ambiguous" else 1)
            bank.append(
                [
                    tx_id,
                    tx_day.strftime("%d.%m.%Y"),
                    "руб.",
                    value,
                    fee,
                    code if n <= 495 else "NO-REF",
                    kind,
                ]
            )
            tx_ids.append(tx_id)
        truth[code] = dict(
            state=state,
            paid=str(payment if n <= 495 else 0),
            refund=str(refund),
            allocated=tx_ids if state == "matched" else [],
            fee=str(fees),
            cost=str(cost),
        )
    bank[-1] = bank[-2].copy()
    write_csv(root / "orders.csv", orders)
    write_csv(root / "bank.csv", bank)
    return truth


def invoice(root, n):
    number = f"INV-{2500 + n}"
    day = date(2026, 11, 1) + timedelta(days=n)
    total = Decimal(1250 + n * 31) + Decimal("0.50")
    party = VENDORS[n % 5]
    lines = [
        "PAPER   /   LAB",
        f"Invoice: {number}",
        f"Date: {day.isoformat()}",
        f"Vendor: {party}",
        "Currency: RUB",
        "Item: Paper kit   x 1   500.00",
        f"Item: Color set   x 1   {total - 500}",
        f"Total: {total}",
    ]
    group = "text" if n < 10 else "scan" if n < 20 else "hard"
    path = root / f"{group}_{n + 1:02}.pdf"
    obj = canvas.Canvas(str(path), pagesize=(500, 620), invariant=1)
    obj.setTitle("Paper Lab / Synthetic invoice")
    if group == "text":
        for i, line in enumerate(lines):
            obj.setFont("Helvetica-Bold" if i in (0, 7) else "Helvetica", 21 if i == 0 else 15)
            obj.setFillColorRGB(0.04, 0.18, 0.29)
            obj.drawString(42, 554 - i * 57, line)
        obj.line(42, 528, 440, 528)
        obj.line(42, 187, 440, 187)
    else:
        img = Image.new("RGB", (1250, 1550), "#ffffff")
        draw = ImageDraw.Draw(img)
        for i, line in enumerate(lines):
            font = ImageFont.truetype("DejaVuSans.ttf", 50 if i == 0 else 42)
            draw.text((110, 110 + i * 140), line, font=font, fill="#102e49")
        draw.line((110, 203, 1130, 203), fill="#3a6986", width=3)
        draw.line((110, 1053, 1130, 1053), fill="#3a6986", width=3)
        if group == "hard":
            # Low-resolution scans, ink stamps, skew and motion blur. Reference remains untouched.
            y = 260 if n % 2 == 0 else 1090
            draw.ellipse((382, y - 52, 576, y + 113), outline="#625197", width=12)
            draw.line((260, y + 19, 566, y + 27), width=6, fill="#625197")
            img = img.resize((475, 589)).rotate(
                (n % 4 - 1.5) * 2.1, fillcolor="#eeeae0", resample=Image.Resampling.BICUBIC
            )
            img = img.filter(ImageFilter.GaussianBlur(0.55 + (n % 3) * 0.25))
        obj.drawImage(ImageReader(img), 0, 0, width=500, height=620)
    obj.showPage()
    obj.save()
    return path.name, dict(
        group=group, number=number, date=day.isoformat(), amount=str(total), party=party, currency="RUB"
    )


def generate(root: Path, include_docs=True):
    root.mkdir(parents=True, exist_ok=True)
    suppliers(root)
    result = {
        "orders": finance(root),
        "suppliers": {"valid": 9900, "invalid": 100},
        "documents": dict(invoice(root, n) for n in range(30)) if include_docs else {},
    }
    (root / "reference.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return result


if __name__ == "__main__":
    from .db import ROOT

    generate(ROOT / "fixtures")
