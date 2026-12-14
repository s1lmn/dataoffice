"""The only outbound adapter. No arbitrary URLs, user-selected sheet IDs or overwrite paths."""

import json
import os
import random
import re
import time
from pathlib import Path
from urllib.parse import quote

import requests
from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

from . import db
from .exports import summary_cells
from .tabular import Invalid


def plan(report):
    cells = [[str(value) if value is not None else "" for value in row] for row in summary_cells(report)]
    rid = report["id"]
    return dict(
        title="DataOffice_" + rid[:16],
        sheet_id=int(rid[:7], 16) + 1,
        cells=cells,
        range=f"A1:B{len(cells)}",
    )


def enabled():
    return (
        not db.DEMO
        and os.getenv("SHEETS_WRITE") == "TEST_ONLY"
        and bool(os.getenv("SHEETS_KEY_FILE"))
        and bool(os.getenv("SHEETS_TEST_ID"))
    )


def preview(report):
    return plan(report) | {
        "mode": "Adapter unverified" if enabled() else "Simulator",
        "dry_run": True,
        "confirmation": report["id"][:12],
    }


def simulate(payload):
    title = payload["title"]
    with db.tx() as c:
        if not db.exists(c, db.simulator, title):
            c.execute(db.simulator.insert().values(id=title, cells=payload["cells"]))
        actual = db.one(c, db.simulator, title)["cells"]
        if actual != payload["cells"]:
            raise Invalid("Существующий диапазон отличается, запись запрещена")
    return {"mode": "Simulator", "verified": True, "title": title, "range": payload["range"]}


def batch(payload):
    sid, cells = payload["sheet_id"], payload["cells"]
    grid = {"rowCount": len(cells), "columnCount": 2}
    values = [{"values": [{"userEnteredValue": {"stringValue": x}} for x in row]} for row in cells]
    return {
        "requests": [
            {
                "addSheet": {
                    "properties": {"sheetId": sid, "title": payload["title"], "gridProperties": grid}
                }
            },
            {
                "updateCells": {
                    "rows": values,
                    "start": {"sheetId": sid, "rowIndex": 0, "columnIndex": 0},
                    "fields": "userEnteredValue",
                }
            },
        ]
    }


class TestBook:
    def __init__(self):
        target = os.getenv("SHEETS_TEST_ID", "")
        if not enabled() or not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", target):
            raise Invalid("Тестовая интеграция выключена")
        info = json.loads(Path(os.environ["SHEETS_KEY_FILE"]).read_text())
        if info.get("token_uri") != "https://oauth2.googleapis.com/token":
            raise Invalid("Нестандартный OAuth адрес запрещён")
        creds = service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/spreadsheets"]
        )
        self.http = AuthorizedSession(creds)
        self.url = "https://sheets.googleapis.com/v4/spreadsheets/" + target

    def get(self, path):
        for attempt in range(3):
            try:
                res = self.http.get(self.url + path, timeout=6, allow_redirects=False)
            except requests.RequestException:
                res = None
            if res is not None and res.status_code == 200:
                return res.json()
            if res is not None and res.status_code not in (429, 500, 502, 503, 504):
                break
            delay = res.headers.get("Retry-After", "") if res is not None else ""
            backoff = int(delay) if delay.isdigit() else 2**attempt + random.random()
            if backoff > 8 or attempt == 2:
                break
            time.sleep(backoff)
        raise Invalid("Чтение Sheets не подтверждено, проверьте тестовую таблицу")

    def write_checked(self, payload):
        title, sid = payload["title"], payload["sheet_id"]
        sheets = self.get("?fields=sheets(properties(sheetId,title))").get("sheets", [])
        props = [x["properties"] for x in sheets]
        if not any(p["title"] == "DATAOFFICE_TEST_ONLY" for p in props):
            raise Invalid("Нет контрольного листа DATAOFFICE_TEST_ONLY")
        if not any(p["title"] == title and p["sheetId"] == sid for p in props):
            if any(p["title"] == title or p["sheetId"] == sid for p in props):
                raise Invalid("Коллизия имени или ID: запись запрещена")
            # Adding a new tab and populating it is a single atomic batch. Never update an existing tab.
            try:
                res = self.http.post(
                    self.url + ":batchUpdate", json=batch(payload), timeout=8, allow_redirects=False
                )
            except requests.RequestException:
                res = None
            if res is not None and res.status_code in (400, 401, 403, 429):
                raise Invalid("Пакет отклонён Sheets. Проверьте квоты и права")
            # A timeout can mean the write succeeded. Never repeat this POST on uncertain receipt.
        path = "/values/" + quote(f"'{title}'!{payload['range']}", safe="")
        rows = self.get(path + "?valueRenderOption=FORMULA").get("values", [])
        if [(r + ["", ""])[:2] for r in rows] != payload["cells"]:
            raise Invalid("Результат не подтверждён, требуется проверка таблицы. Перезапись запрещена")
        return {"mode": "Sandbox verified", "verified": True, "title": title, "range": payload["range"]}


def commit(report, confirmation, actor):
    if confirmation != report["id"][:12]:
        raise Invalid("Неверный код подтверждения")
    payload = plan(report)
    result = TestBook().write_checked(payload) if enabled() else simulate(payload)
    with db.tx() as c:
        db.log(c, actor, "sheets:" + result["mode"], report["id"])
    return result
