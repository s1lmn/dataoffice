import io
import os
import time
from decimal import Decimal

import pytest
import sqlalchemy as sa
from openpyxl import Workbook, load_workbook
from PIL import Image, ImageDraw, ImageFont

from dataoffice import db, documents, fixtures, ledger, tabular, worker
from tests.conftest import login, task

ORDERS = """code;date;currency;amount;cost;product;party
A1;2026-12-01;RUB;1000;450;=SUM(1+2);Polar
A2;01.12.2026;руб.;1000;200;Set;Polar
A3;01/12/2026;RUB;1000;200;Kit;North
A4;01/12/2026;RUB;1000;200;Kit;North
A5;01/12/2026;RUB;1000;200;Kit;North
A6;01/12/2026;RUB;1000;200;Kit;North
"""
BANK = """code;date;currency;amount;fee;reference;direction
T1;01.12.2026;RUB;300;10;A1;payment
T2;02.12.2026;RUB;700;10;A1;payment
T3;05.12.2026;RUB;100;2;A1;refund
T4;18.12.2026;RUB;1000;10;A2;payment
T5;01.12.2026;RUB;600;10;A3;payment
T6;01.12.2026;RUB;1000;10;wrong;payment
T7;01.12.2026;USD;1000;10;A5;payment
T8;01.12.2026;RUB;1001;10;A6;payment
T8;01.12.2026;RUB;1001;10;A6;payment
"""


def ingest(name, body, kind):
    blob = tabular.save_blob(name, body.encode(), "operator")
    return tabular.run_table(blob, tabular.Profile(kind=kind), "operator")


def reconcile():
    ingest("orders.csv", ORDERS, "orders")
    ingest("bank.csv", BANK, "bank")
    return ledger.reconcile("operator")


def test_amount_and_date_rules():
    assert tabular.number("1 002,44") == Decimal("1002.44")
    assert tabular.currency("₽") == "RUB"
    assert tabular.parse_day("15/12/2026") == "2026-12-15"
    for value in ["1.001", "0.0003", "1,234.56", "Infinity", "-1", "1e5"]:
        with pytest.raises(ValueError):
            tabular.number(value)
    for value in ["31/02/2026", "12/23/2026", "01/02/03"]:
        with pytest.raises(ValueError):
            tabular.parse_day(value)


def test_sheet_header_type_profile_and_replay(client):
    login(client, "operator")
    book = Workbook()
    book.active.append(["Skip this"])
    ws = book.create_sheet("Prices")
    ws.append(["Price list"])
    ws.append(["Item", "Day", "Currency", "Cost A", "Product", "Party"])
    ws.append(["0001", "01/12/2026", "₽", "2 001,44", "  Album ", " Lab "])
    ws.append(["0002", "01/12/2026", "₽", -1, "Other", "Lab"])
    stream = io.BytesIO()
    book.save(stream)

    def upload():
        return client.post("/imports", files={"file": ("products.xlsx", stream.getvalue())}).json()

    item = upload()
    assert not item["duplicate"] and upload()["duplicate"]
    key = item["id"]
    config = {
        "sheet": "Prices",
        "kind": "catalog",
        "header": 2,
        "mapping": {"code": "Item", "amount": "Cost A"},
    }
    preview = client.post("/mappings/preview", json={"file": key, "profile": config}).json()
    assert preview["rows"][0]["data"] == {
        "code": "0001",
        "day": "2026-12-01",
        "amount": 2001.44,
        "currency": "RUB",
        "product": "Album",
        "party": "Lab",
    }
    assert "amount" in preview["rows"][1]["errors"]
    assert client.post("/profiles", json={"name": "PL", "profile": config}).json()["version"] == 1
    assert client.post("/profiles", json={"name": "PL", "profile": config}).json()["version"] == 1
    assert (
        client.post("/profiles", json={"name": "PL", "profile": config | {"header": 3}}).json()["version"]
        == 2
    )
    result = task(client, f"/imports/{key}/run", config)
    assert (result["good"], result["bad"]) == (1, 1)
    assert task(client, f"/imports/{key}/run", config)["reused"]
    issue = client.get("/issues").json()[0]
    assert issue["line"] == 4 and issue["sheet"] == "Prices"
    assert (
        client.post("/issues/" + issue["id"] + "/correct", json={"changes": {"Cost A": "-3"}}).status_code
        == 422
    )
    assert (
        client.post(
            "/issues/" + issue["id"] + "/correct", json={"changes": {"Cost A": "33,99"}}
        ).status_code
        == 200
    )
    src = client.get("/sources/" + issue["id"]).json()
    assert src["row"]["raw"]["Cost A"] == "-1"
    assert src["normalized"]["amount"] == 33.99 and len(src["reviews"]) == 1
    assert not client.get("/issues").json()
    assert client.get("/workspace").json()["kinds"]["catalog"] == 2
    assert client.request("DELETE", "/imports/" + key, json={}).status_code == 403


def test_ledger_rounding_and_scenario_is_not_additive():
    assert reconcile() == {"matched": 1, "partial": 1, "ambiguous": 3, "unmatched": 1}
    actual = ledger.report(ledger.Options(tax_pct=6), "operator")
    no_fee = ledger.report(ledger.Options(tax_pct=6, fee_mode="scenario", acquiring_pct=3), "operator")
    # 1000 - 100 - 450 - (10 + 10 + 2) - 54
    assert actual["summary"]["profit"] == "374.00"
    assert no_fee["summary"]["profit"] == "366.00"
    assert no_fee["summary"]["recorded"] == "22.00"
    assert ledger.money(Decimal(".005")) == Decimal(".01")
    other = ledger.report(ledger.Options(currency="USD"), "operator")
    assert other["summary"]["count"] == 0 and other["summary"]["margin"] is None
    with db.engine.connect() as c:
        a, b, d = [db.one(c, db.reports, s["report"]) for s in (actual, no_fee, other)]
    assert ledger.compare(a, b)["fee"] == "8.00"
    with pytest.raises(tabular.Invalid):
        ledger.compare(a, d)
    assert ledger.report(ledger.Options(product="Kit"), "operator")["summary"]["count"] == 0
    assert ledger.report(ledger.Options(party="North"), "operator")["summary"]["count"] == 0
    assert ledger.report(ledger.Options(start="2026-12-02"), "operator")["summary"]["count"] == 0


def test_manual_approval_and_prevent_double_spend(client):
    reconcile()
    login(client)
    items = {row["code"]: row for row in client.get("/matches").json()}
    assert not items["A5"]["paid"]
    assert items["A2"]["state"] == "ambiguous" and items["A3"]["state"] == "partial"

    def decide(order, ids):
        return client.post(
            "/matches/" + items[order]["id"] + "/approve",
            json={"tx_ids": ids, "version": items[order]["version"], "reason": "Verified"},
        )

    assert decide("A5", items["A5"]["tx_ids"]).status_code == 422
    assert decide("A3", items["A3"]["tx_ids"]).status_code == 422
    assert decide("A4", items["A1"]["tx_ids"]).status_code == 422
    assert decide("A2", items["A2"]["tx_ids"] * 2).status_code == 422
    assert decide("A2", items["A2"]["tx_ids"]).json()["state"] == "manual"
    assert decide("A2", items["A2"]["tx_ids"]).status_code == 422
    assert decide("A4", items["A2"]["tx_ids"]).status_code == 422
    detail = client.get("/matches/" + items["A4"]["id"]).json()
    free = next(t["id"] for t in detail["free"] if t["code"] == "T6")
    assert decide("A4", [free]).status_code == 200
    assert task(client, "/reconciliations", {})["manual"] == 2
    assert task(client, "/reports", {})["summary"]["count"] == 3
    assert len(client.get("/matches?state=confirmed").json()) == 3
    with db.engine.connect() as c:
        assert c.scalar(sa.select(sa.func.count()).select_from(db.allocs)) == 5


def test_full_export_and_api_no_formula(client):
    reconcile()
    login(client)
    snap = task(client, "/reports", {})
    assert snap == task(client, "/reports", {})
    key = snap["report"]
    data = client.get("/reports/" + key).json()
    assert data["result"]["entries"][0]["product"] == "=SUM(1+2)"
    a = task(client, "/exports", {"format": "xlsx", "report": key})
    res = client.get("/exports/" + a["file"])
    assert db.digest(res.content) == a["sha256"]
    book = load_workbook(io.BytesIO(res.content))
    assert book["Заказы"]["C2"].value == "'=SUM(1+2)"
    assert all(cell.data_type != "f" for ws in book for row in ws for cell in row)
    assert book["Заказы"]["H2"].value == 900
    b = task(client, "/exports", {"format": "csv", "report": key})
    assert "'=SUM(1+2)" in client.get("/exports/" + b["file"]).content.decode("utf-8-sig")
    assert client.get("/exports/" + "a" * 64 + ".csv").status_code == 404


def test_pdf_review_version_and_history(client, tmp_path):
    login(client, "operator")
    name, _ = fixtures.invoice(tmp_path, 0)
    item = client.post("/imports", files={"file": (name, (tmp_path / name).read_bytes())}).json()
    endpoint = "/documents/" + item["id"]
    for _ in range(120):
        r = client.get(endpoint)
        if r.status_code == 200:
            break
        time.sleep(0.05)
    assert r.status_code == 200
    assert r.json()["fields"]["number"]["value"] == "INV-2500"
    assert client.get(endpoint + "/pages/1").headers["content-type"] == "image/png"
    assert client.get(endpoint + "/pages/2").status_code == 404
    review = {"version": 1, "values": {"amount": ""}, "reason": "Insufficient", "confirm": True}
    assert client.post(endpoint + "/review", json=review).status_code == 422
    review["values"]["amount"] = "1234,56"
    assert client.post(endpoint + "/review", json=review).json()["confirmed"]
    assert client.post(endpoint + "/review", json=review).status_code == 422
    action = client.get(endpoint).json()["reviews"][0]
    assert action["before"]["amount"] == "1250.50" and action["after"]["amount"] == "1234.56"


@pytest.mark.parametrize("fmt", ["JPEG", "PNG"])
def test_image_with_unknown_fields(fmt):
    image = Image.new("RGB", (850, 210), "white")
    font = ImageFont.truetype("DejaVuSans.ttf", 48)
    ImageDraw.Draw(image).text((40, 60), "Total: 512.00", fill="black", font=font)
    buf = io.BytesIO()
    image.save(buf, fmt)
    blob = tabular.save_blob("partial." + fmt.lower(), buf.getvalue(), "operator")
    documents.recognize(blob, "operator")
    with db.engine.connect() as c:
        fields = db.one(c, db.docs, blob["id"])["fields"]
    assert fields["amount"]["value"] == "512.00" and fields["amount"]["bbox"]
    assert fields["number"]["value"] == "" and fields["number"]["uncertain"]


def test_scheduler_and_idempotence():
    tabular.save_profile("Orders", tabular.Profile(kind="orders"), "operator")
    path = db.ROOT / "inbox" / "Orders__first.csv"
    path.write_text(ORDERS)
    os.utime(path, (1, 1))
    link = path.with_name("Orders__link.csv")
    link.unlink(missing_ok=True)
    link.symlink_to(path)
    worker.scan_inbox()
    worker.scan_inbox()
    assert worker.tick()
    worker.scan_inbox()
    assert not worker.tick()
    with db.engine.connect() as c:
        assert len(ledger.register(c, "orders")) == 6
        assert c.scalar(sa.select(sa.func.count()).select_from(db.files)) == 1


def test_worker_retry_and_cancel(monkeypatch):
    first = worker.submit("report", {}, "operator")
    worker.cancel(first["id"], "operator")
    assert not worker.tick()
    second = worker.submit("report", {}, "operator")

    def broken(job):
        raise OSError("never display this sensitive error")

    monkeypatch.setattr(worker, "process", broken)
    for i in range(3):
        assert worker.tick()
        with db.engine.connect() as c:
            result = db.one(c, db.jobs, second["id"])
        assert "sensitive" not in result["error"]
        if i < 2:
            assert result["state"] == "queued" and result["next_run"] > time.time()
            worker.update(second["id"], next_run=0)
    assert result["state"] == "failed" and result["attempts"] == 3
    with pytest.raises(tabular.Invalid):
        worker.cancel(second["id"], "operator")


def test_late_refund_blocks_stale_review_and_preserves_old_xlsx(client):
    reconcile()
    login(client)
    original = client.get("/matches?query=A2").json()[0]
    path = "/matches/" + original["id"]

    def decide(row, selected=None):
        return client.post(
            path + "/approve",
            json={
                "version": row["version"],
                "tx_ids": row["tx_ids"] if selected is None else selected,
                "reason": "Проверено по банковскому реестру",
            },
        )

    manual = decide(original).json()
    assert manual["state"] == "manual"
    opts = {"tax_pct": 6}
    before = task(client, "/reports", opts)
    assert before["summary"]["count"] == 2
    old_path = "/reports/" + before["report"]
    old_data = client.get(old_path).json()
    artifact = task(client, "/exports", {"format": "xlsx", "report": before["report"]})
    file_url = "/exports/" + artifact["file"]
    saved_bytes = client.get(file_url).content

    # A new import finishes while the controller's previous dialog is still open.
    incoming = BANK.splitlines()[0] + "\nT9;20.12.2026;RUB;100;2;A2;refund\n"
    blob = client.post("/imports", files={"file": ("late.csv", incoming.encode())}).json()
    assert task(client, "/imports/" + blob["id"] + "/run", {"kind": "bank"})["good"] == 1
    assert decide(manual).status_code == 422
    pending = task(client, "/reports", opts)
    assert pending["summary"]["count"] == 1 and pending["summary"]["profit"] == "374.00"
    held = client.get(path).json()
    assert held["state"] == "review" and held["version"] == manual["version"] + 1
    assert {t["code"] for t in held["transactions"]} == {"T4", "T9"}
    assert held["refunds"] == 100
    assert client.get("/matches?state=review").json()[0]["id"] == original["id"]
    assert decide(held, manual["tx_ids"]).status_code == 422
    assert task(client, "/reports", opts) == pending
    assert client.get(path).json()["reviews"] == held["reviews"]
    assert [r["actor"] for r in held["reviews"]] == ["admin", "system"]
    with db.engine.connect() as c:
        held_ids = c.scalars(sa.select(db.allocs.c.tx_id).where(db.allocs.c.match_id == original["id"]))
        assert list(held_ids) == manual["tx_ids"]
    assert client.get(old_path).json() == old_data
    assert client.get(file_url).content == saved_bytes

    final = decide(held).json()
    assert final["state"] == "manual"
    revised = task(client, "/reports", opts)
    assert revised["summary"]["count"] == 2
    assert revised["summary"]["profit"] == "1008.00"  # 374 + 1000 - 100 - 200 - 12 - 54
    assert client.get(old_path + "/compare/" + revised["report"]).json()["profit"] == "-96.00"
    held_diff = client.get(old_path + "/changes/" + pending["report"]).json()
    assert held_diff["changed"] == 1
    assert held_diff["rows"][0]["after"] == "review"
    assert held_diff["rows"][0]["removed"] == ["T4"]
    delta = client.get(old_path + "/changes/" + revised["report"]).json()
    assert delta["changed"] == 1 and not delta["settings"]
    row = delta["rows"][0]
    assert row["code"] == "A2" and row["added"] == ["T9"] and not row["removed"]
    assert row["delta"] == {
        "gross": "0.00",
        "refunds": "100.00",
        "net": "-100.00",
        "fee": "2.00",
        "tax": "-6.00",
        "cost": "0.00",
        "profit": "-96.00",
    }
    assert client.get(old_path).json() == old_data
    assert client.get(file_url).content == saved_bytes
    assert task(client, "/reports", opts) == revised
    export = task(client, "/exports", {"format": "xlsx", "report": revised["report"]})
    book = load_workbook(io.BytesIO(client.get("/exports/" + export["file"]).content), read_only=True)
    assert book["Операции"].max_row == 6  # header + five unique bank rows
    assert book["Заказы"]["H3"].value == 900
    book.close()
    # Neither a direct edit nor reject → reapprove may drop the refund.
    assert decide(final, manual["tx_ids"]).status_code == 422
    assert task(client, "/reports", opts) == revised
    rejected = client.post(
        path + "/approve",
        json={
            "version": final["version"],
            "tx_ids": [],
            "reject": True,
            "reason": "До уточнения",
        },
    ).json()
    assert rejected["state"] == "rejected"
    assert decide(rejected, manual["tx_ids"]).status_code == 422
    assert client.get(path).json()["state"] == "rejected"
    assert task(client, "/reports", opts)["summary"]["count"] == 1
    assert decide(rejected, final["tx_ids"]).json()["state"] == "manual"
    assert task(client, "/reports", opts) == revised


def test_rejected_order_reopens_only_when_evidence_changes():
    reconcile()
    with db.engine.connect() as c:
        key = c.scalar(sa.select(db.records.c.id).where(db.records.c.code == "A3"))
        original = db.one(c, db.matches, key)
    ledger.approve(key, original["version"], [], "Не хватает оплаты", True, "admin")
    assert ledger.reconcile("operator")["rejected"] == 1
    ingest("topup.csv", BANK.splitlines()[0] + "\nTA;03.12.2026;RUB;400;1;A3;payment\n", "bank")
    assert ledger.reconcile("operator")["review"] == 1
    with db.engine.connect() as c:
        current = db.one(c, db.matches, key)
        assert current["paid"] == Decimal("1000.00") and len(current["tx_ids"]) == 2
    ledger.approve(key, current["version"], [], "Нужно уточнить отправителя", True, "admin")
    assert ledger.reconcile("operator")["rejected"] == 1


def test_snapshot_comparison_explains_filters_and_permissions(client):
    reconcile()
    original = ledger.report(ledger.Options(), "operator")["report"]
    filtered = ledger.report(ledger.Options(product="Kit"), "operator")["report"]
    other = ledger.report(ledger.Options(currency="USD"), "operator")["report"]
    path = "/reports/" + original + "/changes/"
    assert client.get(path + filtered).status_code in (401, 403)
    login(client, "viewer")
    assert client.get(path + other).status_code == 422
    assert client.get(path + filtered + "?limit=51").status_code == 422
    delta = client.get(path + filtered + "?limit=1").json()
    assert delta["settings"] == ["product"] and delta["changed"] == 2
    assert delta["rows"][0]["code"] == "A1"
    assert delta["rows"][0]["after"] == "outside"
    assert delta["rows"][0]["delta"]["net"] == "-900.00"
    next_row = client.get(path + filtered + "?offset=1&limit=1").json()["rows"][0]
    assert next_row["code"] == "A2" and next_row["before"] == "ambiguous"
    assert client.get(path + original).json()["changed"] == 0


def test_equal_totals_do_not_hide_swapped_orders():
    # A and B offset exactly. A totals-only comparison would miss both.
    def snap(code):
        item = {
            "id": code,
            "code": code,
            "status": "manual",
            "gross": "20.25",
            "net": "20.25",
            "profit": "20.25",
        }
        summary = {
            k: item.get(k, "0.00") for k in ("gross", "refunds", "net", "cost", "tax", "fee", "profit")
        }
        return {
            "id": code,
            "options": {},
            "result": {
                "summary": dict(summary, currency="RUB"),
                "entries": [item],
                "transactions": [],
                "exceptions": [{"code": code, "status": "unallocated"}],
            },
        }

    diff = ledger.changes(snap("A"), snap("B"))
    assert diff["changed"] == 2 and diff["totals"]["profit"] == "0.00"
    assert [row["delta"]["net"] for row in diff["rows"]] == ["-20.25", "20.25"]
