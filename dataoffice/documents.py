"""Offline document recognition. The original is never rendered directly by a browser."""

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from . import db
from .tabular import CODE, Invalid, currency, number, parse_day

PATTERNS = {
    "number": r"(?:invoice(?:\s+(?:no\.?|number))?|сч[её]т(?: на оплату)?|номер)\s*[:№#]?\s*([\w./-]{1,64})",
    "date": r"(?:date|дата)\s*:?\s*([0-9./-]{8,10})",
    "party": r"(?:vendor|supplier|поставщик|контрагент|получатель)\s*:\s*(.{1,160})",
    "currency": r"(?:currency|валюта)\s*:?\s*(\S{1,8})",
    "amount": r"(?:total|итого|к оплате|всего)\s*:?\s*([\d .,\u00a0]+)(?:\s*[A-Za-z₽€$]{1,3})?",
    "items": r"(?:item|позиция|товар)\s*:\s*(.{1,256})",
}


def checked(key, value):
    value = value.strip()
    if not value or len(value) > 2048 or "\x00" in value:
        raise ValueError("Пустое или слишком длинное значение")
    if key == "date":
        return parse_day(value)
    if key == "currency":
        return currency(value)
    if key == "number" and not CODE.fullmatch(value):
        raise ValueError("Неверный номер")
    if key == "amount":
        return str(number(value))
    return value


def extract(pages):
    output = {}
    for name, pattern in PATTERNS.items():
        found = []
        for page, payload in enumerate(pages, 1):
            for line in payload["lines"]:
                match = re.fullmatch(pattern, line["text"].strip(), flags=re.IGNORECASE)
                if not match:
                    continue
                try:
                    value = checked(name, match.group(1))
                except ValueError:
                    continue
                found.append(
                    dict(page=page, value=value, bbox=line["bbox"], confidence=line["confidence"])
                )
        if name == "items" and found:
            field = found[0] | {
                "value": "\n".join(x["value"] for x in found)[:2048],
                "confidence": min(x["confidence"] for x in found),
                "lines": found,
            }
        elif found and len({x["value"] for x in found}) == 1:
            field = found[0]
        else:
            field = dict(value="", confidence=0, page=None, bbox=None)
        field["uncertain"] = field["confidence"] < 0.90
        output[name] = field
    return output


def parse(blob):
    sha = blob["id"]
    env = {"PATH": os.defpath, "OMP_THREAD_LIMIT": "1", "LANG": "C.UTF-8"}
    if os.getenv("TESSDATA_PREFIX"):
        env["TESSDATA_PREFIX"] = os.environ["TESSDATA_PREFIX"]
    with tempfile.TemporaryDirectory(dir=db.ROOT / "preview") as tmp:
        cmd = [
            sys.executable,
            "-I",
            str(Path(__file__).with_name("parser_child.py").resolve()),
            str(db.ROOT / "blobs" / sha),
            blob["ext"],
        ]
        process = subprocess.Popen(
            cmd,
            cwd=tmp,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            raw = process.communicate(timeout=48)[0]
        except subprocess.TimeoutExpired as exc:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise Invalid("Лимит 48 секунд на распознавание") from exc
        if process.returncode or len(raw) > 4_000_000:
            raise Invalid("Не удалось извлечь документ: формат, защита, активные объекты или лимит")
        pages = json.loads(raw)
        folder = db.ROOT / "preview" / sha
        folder.mkdir(exist_ok=True, mode=0o700)
        for page in range(1, len(pages) + 1):
            (Path(tmp) / f"{page}.png").replace(folder / f"{page}.png")
    return pages


def recognize(blob, actor):
    key = blob["id"]
    with db.engine.connect() as c:
        if db.exists(c, db.docs, key):
            return {"document": key, "reused": True}
    pages = parse(blob)
    item = dict(
        id=key,
        file_id=key,
        pages=len(pages),
        fields=extract(pages),
        engine=", ".join(sorted(set(p["mode"] for p in pages))),
        confirmed=False,
        version=1,
    )
    with db.tx() as c:
        c.execute(db.docs.insert().values(**item))
        db.log(c, actor, "recognized", key)
    return {"document": key}


def review(key, values, version, confirm, reason, actor):
    with db.tx() as c:
        doc = db.one(c, db.docs, key)
        if doc["version"] != version:
            raise Invalid("Карточка уже изменена. Обновите страницу")
        fields = doc["fields"]
        if not values.keys() <= fields.keys():
            raise Invalid("Неизвестное поле")
        before = {name: item["value"] for name, item in fields.items()}
        for name, value in values.items():
            if value == before[name]:
                continue
            try:
                parsed = checked(name, value) if value.strip() else ""
            except ValueError as exc:
                raise Invalid(f"{name}: {exc}") from exc
            fields[name].update(value=parsed, manual=True, uncertain=not parsed)
        after = {name: item["value"] for name, item in fields.items()}
        if confirm and not all(after.values()):
            raise Invalid("Сначала проверьте и заполните все поля, либо сохраните черновик")
        c.execute(
            db.docs.update()
            .where(db.docs.c.id == key)
            .values(fields=fields, version=version + 1, confirmed=confirm)
        )
        db.history(
            c,
            key,
            actor,
            before | {"confirmed": doc["confirmed"]},
            after | {"confirmed": confirm},
            reason,
        )
        return db.one(c, db.docs, key)
