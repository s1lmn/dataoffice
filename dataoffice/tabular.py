"""Lossless staging and validation. A numeric parse error is never coerced to zero."""

from __future__ import annotations

import csv
import io
import itertools
import re
import zipfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path, PurePosixPath
from typing import Literal

import pandas as pd
import sqlalchemy as sa
from defusedxml import ElementTree
from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import db

MAX_BYTES = 10 * 1024 * 1024
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_ROWS = 20_000
MAX_COLS = 40
MAX_CELL = 512
TABLES = {"csv", "xlsx"}
MEDIA = {"pdf", "jpg", "jpeg", "png"}
REQUIRED = {
    "catalog": ["code", "day", "currency", "amount", "product", "party"],
    "orders": ["code", "day", "currency", "amount", "cost", "product", "party"],
    "bank": ["code", "day", "currency", "amount", "fee", "reference", "direction"],
}
ALIASES = {
    "code": ["id", "код", "артикул", "номер", "заказ", "операция"],
    "day": ["date", "дата", "дата операции"],
    "currency": ["валюта", "ccy"],
    "amount": ["price", "сумма", "цена", "итого"],
    "cost": ["себестоимость", "закупка"],
    "fee": ["комиссия", "fees"],
    "product": ["товар", "название", "номенклатура"],
    "party": ["партнер", "контрагент", "поставщик", "клиент"],
    "reference": ["order", "order_id", "заказ", "номер заказа"],
    "direction": ["тип", "тип операции", "type"],
}
ISO = {
    "руб": "RUB",
    "руб.": "RUB",
    "₽": "RUB",
    "р.": "RUB",
    "$": "USD",
    "€": "EUR",
    "¥": "CNY",
    "юань": "CNY",
    "rur": "RUB",
}
CURRENCIES = {"RUB", "USD", "CNY", "EUR", "KZT", "BYN", "GBP", "TRY", "AED", "INR"}
CODE = re.compile(r"[\w][\w./\-]{0,63}", re.UNICODE)


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["catalog", "orders", "bank"] = "catalog"
    sheet: str = Field("", max_length=64)
    header: int = Field(1, ge=1, le=25)
    mapping: dict[str, str] = Field(default_factory=dict, max_length=12)

    @field_validator("mapping")
    @classmethod
    def valid_mapping(cls, mapping):
        if any(key not in ALIASES or len(value) > MAX_CELL for key, value in mapping.items()):
            raise ValueError("Неизвестное поле профиля")
        return mapping


class Invalid(ValueError):
    """Expected input or business failure. Only safe messages may be returned to clients."""


def check_archive(data: bytes):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            members = z.infolist()
            names = [m.filename for m in members]
            if (
                len(members) > 512
                or len(names) != len(set(names))
                or sum(m.file_size for m in members) > MAX_ARCHIVE
            ):
                raise Invalid("Превышен лимит распаковки XLSX")
            if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
                raise Invalid("Не книга Excel")
            for m in members:
                name = m.filename.lower()
                if (
                    m.flag_bits & 1
                    or ".." in PurePosixPath(name).parts
                    or name.startswith("/")
                    or "\\" in name
                    or not name.endswith((".xml", ".rels", "/"))
                    or any(
                        x in name
                        for x in [
                            "vbaproject",
                            "activex",
                            "externallinks",
                            "embeddings",
                            "macrosheet",
                            "connections.xml",
                        ]
                    )
                ):
                    raise Invalid("Вложения, макросы и внешние связи запрещены")
                if name.endswith(".rels") or name == "[content_types].xml":
                    if m.file_size > 512_000:
                        raise Invalid("Слишком много связей XLSX")
                    for node in ElementTree.fromstring(z.read(m)):
                        if (
                            node.get("TargetMode", "").lower() == "external"
                            or "macro" in node.get("ContentType", "").lower()
                        ):
                            raise Invalid("Внешние связи или макросы запрещены")
    except Invalid:
        raise
    except Exception as exc:
        raise Invalid("Повреждённый архив XLSX") from exc


def validate(name, data):
    if (
        not name
        or Path(name).name != name
        or "\\" in name
        or len(name) > 120
        or any(ord(x) < 32 for x in name)
    ):
        raise Invalid("Недопустимое имя файла")
    ext = Path(name).suffix.lower().lstrip(".")
    if not data or len(data) > MAX_BYTES:
        raise Invalid("Допустимо от 1 байта до 10 МиБ")
    if ext == "xlsx":
        check_archive(data)
    elif ext == "csv":
        try:
            data.decode("utf-8-sig")
        except UnicodeError as exc:
            raise Invalid("CSV должен быть в UTF-8") from exc
        if b"\x00" in data or data.startswith((b"MZ", b"PK\x03\x04", b"%PDF")):
            raise Invalid("Недопустимое содержимое CSV")
    elif ext in MEDIA:
        signature = {
            "pdf": b"%PDF-",
            "png": b"\x89PNG\r\n\x1a\n",
            "jpg": b"\xff\xd8\xff",
            "jpeg": b"\xff\xd8\xff",
        }[ext]
        if not data.startswith(signature):
            raise Invalid("Содержимое не соответствует расширению")
    else:
        raise Invalid("Только CSV, XLSX, PDF, PNG, JPG; XLSM запрещён")
    return ext


def save_blob(name, data, actor):
    ext = validate(name, data)
    sha = db.digest(data)
    with db.tx() as c:
        if db.exists(c, db.files, sha):
            return db.one(c, db.files, sha) | {"duplicate": True}
        if (
            c.scalar(sa.select(sa.func.coalesce(sa.func.sum(db.files.c.size), 0))) + len(data)
            > 256 * 1024**2
            or c.scalar(sa.select(sa.func.count()).select_from(db.files)) >= 300
        ):
            raise Invalid("Исчерпана квота рабочего места")
        path = db.ROOT / "blobs" / sha
        path.write_bytes(data)
        item = dict(id=sha, name=name, ext=ext, size=len(data), created=db.utc())
        c.execute(db.files.insert().values(**item))
        db.log(c, actor, "import", sha)
        return item | {"duplicate": False}


def text(value):
    if value is None:
        return ""
    if isinstance(value, datetime) and not value.time().isoformat().strip(":0"):
        return value.date().isoformat()
    return str(value)


def read_table(blob, profile: Profile, limit=MAX_ROWS):
    path = db.ROOT / "blobs" / blob["id"]
    book = None
    try:
        if blob["ext"] == "csv":
            content = path.read_text(encoding="utf-8-sig")
            sample = "\n".join(content.splitlines()[profile.header - 1 : profile.header + 10])
            try:
                delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
            except csv.Error:
                delimiter = max(",;\t|", key=sample.partition("\n")[0].count)
            values = csv.reader(io.StringIO(content), delimiter=delimiter, strict=True)
            sheets, sheet = ["CSV"], "CSV"
        elif blob["ext"] == "xlsx":
            book = load_workbook(
                io.BytesIO(path.read_bytes()), read_only=True, data_only=False, keep_links=False
            )
            sheets = book.sheetnames
            sheet = profile.sheet or sheets[0]
            if sheet not in sheets:
                raise Invalid("Лист не найден в книге")
            ws = book[sheet]
            if (ws.max_row or 0) > MAX_ROWS + 25 or (ws.max_column or 0) > MAX_COLS:
                raise Invalid("Слишком длинный лист или больше 40 столбцов")
            ws.reset_dimensions()
            values = ws.iter_rows(max_col=MAX_COLS + 1, max_row=MAX_ROWS + 26)
        else:
            raise Invalid("Это не табличный файл")
        headers, raw = [], []
        for n, cells in enumerate(values, start=1):
            if n < profile.header:
                continue
            if book is not None:
                if any(x.data_type == "f" for x in cells):
                    raise Invalid("Формулы запрещены: сохраните только значения")
                cells = [text(x.value) for x in cells]
                while cells and not cells[-1]:
                    cells.pop()
            if len(cells) > MAX_COLS or any(
                len(x) > MAX_CELL or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", x) for x in cells
            ):
                raise Invalid("Слишком много колонок, длинное или некорректное значение")
            if n == profile.header:
                headers = [x.strip() for x in cells]
                if not headers or "" in headers or len(headers) != len(set(headers)):
                    raise Invalid("Заголовки должны быть заполнены и уникальны")
                continue
            if n > MAX_ROWS + profile.header:
                raise Invalid("На листе более 20 000 строк")
            if len(cells) > len(headers):
                raise Invalid("Данные выходят за границу заголовка")
            raw.append(cells + [""] * (len(headers) - len(cells)))
            if len(raw) == limit and limit < MAX_ROWS:
                break
        if not headers or not raw:
            raise Invalid("Нет строк под указанным заголовком")
        # String-only framing: do not let pandas infer IDs, strip leading zeroes or turn NA into null.
        frame = pd.DataFrame(raw, columns=headers, dtype=object)
        return sheets, sheet, headers, frame.to_dict("records")
    except Invalid:
        raise
    except Exception as exc:
        raise Invalid("Не удалось прочитать таблицу") from exc
    finally:
        if book is not None:
            book.close()


def mapping_for(headers, profile):
    result = {}
    for name in REQUIRED[profile.kind]:
        aliases = [name, *ALIASES[name]]
        source = profile.mapping.get(name)
        if source is None:
            source = next((h for h in headers if h.lower() in aliases and h not in result.values()), "")
        result[name] = source
    return result


def number(value: str):
    value = re.sub(r"[\s\u00a0\u202f]", "", value)
    if not re.fullmatch(r"-?\d{1,12}(?:[.,]\d{1,2})?", value):
        raise ValueError("нужно число, до 2 знаков после запятой")
    result = Decimal(value.replace(",", "."))
    if result < 0 or result > Decimal("999999999.99"):
        raise ValueError("вне диапазона 0…999 999 999,99")
    return result.quantize(Decimal(".01"))


def parse_day(value):
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError("некорректная дата")


def currency(value):
    cur = ISO.get(value.lower(), value.upper())
    if cur not in CURRENCIES:
        raise ValueError("неподдерживаемая валюта")
    return cur


def normalize(raw, kind, mapping, seen):
    item, errors = {}, {}
    for key in REQUIRED[kind]:
        value = str(raw.get(mapping.get(key), "")).strip()
        try:
            if not value:
                raise ValueError("обязательное поле")
            if key in ("code", "reference") and not CODE.fullmatch(value):
                raise ValueError("до 64 букв или цифр, допустимы . / _ и дефис")
            if key == "code" and value in seen:
                raise ValueError("повтор идентификатора")
            if key == "day":
                value = parse_day(value)
            elif key == "currency":
                value = currency(value)
            elif key in ("amount", "fee", "cost"):
                value = number(value)
                if key == "amount" and value <= 0:
                    raise ValueError("сумма должна быть больше нуля")
            elif key == "direction":
                value = {"возврат": "refund", "приход": "payment", "оплата": "payment"}.get(
                    value.lower(), value.lower()
                )
                if value not in ("payment", "refund"):
                    raise ValueError("ожидается payment или refund")
            item[key] = value
        except ValueError as exc:
            errors[key] = str(exc)
    if not errors:
        seen.add(item["code"])
    return item, errors


def seen_codes(c, kind):
    return set(c.scalars(sa.select(db.records.c.code).where(db.records.c.kind == kind)))


def preview(blob, profile):
    sheets, sheet, headers, raw = read_table(blob, profile, 8)
    mapping = mapping_for(headers, profile)
    result, seen = [], set()
    for line, row in enumerate(raw, profile.header + 1):
        normalized, errors = normalize(row, profile.kind, mapping, seen)
        result.append(dict(line=line, raw=row, data=normalized, errors=errors))
    return dict(sheets=sheets, sheet=sheet, headers=headers, mapping=mapping, rows=result)


def save_profile(name, profile, actor):
    with db.tx() as c:
        latest = (
            c.execute(
                sa.select(db.profiles)
                .where(db.profiles.c.name == name)
                .order_by(db.profiles.c.version.desc())
            )
            .mappings()
            .first()
        )
        config = profile.model_dump()
        if latest and latest["config"] == config:
            return dict(latest)
        item = dict(
            id=db.uid(),
            name=name,
            version=(latest["version"] + 1 if latest else 1),
            config=config,
            created=db.utc(),
        )
        c.execute(db.profiles.insert().values(**item))
        db.log(c, actor, "profile", item["id"])
        return item


def insert_many(c, entity, entries):
    for batch in itertools.batched(entries, 300):
        c.execute(entity.insert(), list(batch))


def run_table(blob, profile, actor):
    with db.engine.connect() as c:
        parsed = (
            c.execute(sa.select(db.batches).where(db.batches.c.file_id == blob["id"])).mappings().all()
        )
    sheets, sheet, headers, raw = read_table(blob, profile)
    mapping = mapping_for(headers, profile)
    if any(x not in headers for x in mapping.values()) or len(set(mapping.values())) != len(mapping):
        raise Invalid("Сопоставьте все обязательные поля с разными колонками")
    config = profile.model_dump() | dict(mapping=mapping, sheet=sheet)
    batch_id = db.digest([blob["id"], config, db.VERSION])
    with db.tx() as c:
        if db.exists(c, db.batches, batch_id):
            return db.one(c, db.batches, batch_id) | {"reused": True}
        if any(item["profile"]["sheet"] == sheet for item in parsed):
            raise Invalid("Лист уже обработан. Исправьте исключения в разделе качества")
        seen = seen_codes(c, profile.kind)
        staged, ready, errors = [], [], []
        for line, row in enumerate(raw, profile.header + 1):
            source = db.digest([batch_id, line])
            staged.append(dict(id=source, batch=batch_id, sheet=sheet, line=line, raw=row))
            data, problems = normalize(row, profile.kind, mapping, seen)
            if problems:
                errors.append(dict(id=source, source=source, errors=problems, resolved=False))
            else:
                ready.append(dict(id=source, source=source, kind=profile.kind, **data))
        item = dict(
            id=batch_id,
            file_id=blob["id"],
            profile=config,
            rules=db.VERSION,
            kind=profile.kind,
            state="done",
            good=len(ready),
            bad=len(errors),
            created=db.utc(),
        )
        c.execute(db.batches.insert().values(**item))
        insert_many(c, db.rows, staged)
        insert_many(c, db.records, ready)
        insert_many(c, db.issues, errors)
        db.log(c, actor, "normalized", batch_id)
        return item


def correct_issue(key, changes, actor):
    with db.tx() as c:
        issue = db.one(c, db.issues, key)
        if issue["resolved"]:
            raise Invalid("Строка уже исправлена")
        origin = db.one(c, db.rows, key)
        batch = db.one(c, db.batches, origin["batch"])
        if not set(changes) <= set(origin["raw"]):
            raise Invalid("Указаны неизвестные поля")
        raw = origin["raw"] | changes
        kind = batch["kind"]
        row, errors = normalize(raw, kind, batch["profile"]["mapping"], seen_codes(c, kind))
        if errors:
            raise Invalid("; ".join(f"{field}: {error}" for field, error in errors.items()))
        c.execute(db.records.insert().values(id=key, source=key, kind=kind, **row))
        c.execute(db.issues.update().where(db.issues.c.id == key).values(resolved=True))
        c.execute(
            db.batches.update()
            .where(db.batches.c.id == origin["batch"])
            .values(good=batch["good"] + 1, bad=batch["bad"] - 1)
        )
        db.history(c, key, actor, origin["raw"], raw, "Коррекция строки")
        return row
