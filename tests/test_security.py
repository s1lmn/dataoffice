import io
import zipfile

import pytest
from openpyxl import Workbook
from pypdf import PdfWriter

from dataoffice import db, documents, exports, reset_demo, tabular
from tests.conftest import login


def test_login_role_csrf_expiry_and_logout(client):
    assert client.get("/workspace").status_code == 401
    assert client.post("/login", json={}).status_code == 403
    res = login(client, "viewer")
    cookie = res.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert client.get("/workspace").status_code == 200
    assert client.post("/exports", json={"format": "registry"}).status_code == 403
    assert client.post("/reports", json={}).status_code == 403
    assert client.post("/imports", files={"file": ("test.csv", b"abc")}).status_code == 403
    assert client.post("/logout", headers={"X-CSRF-Token": "incorrect"}).status_code == 403
    assert client.post("/logout", headers={"Origin": "https://other.invalid"}).status_code == 403
    assert client.post("/logout").status_code == 200
    assert client.get("/workspace").status_code == 401
    login(client, "operator")
    assert (
        client.post(
            "/matches/" + "1" * 64 + "/approve", json={"version": 1, "tx_ids": [], "reason": "n"}
        ).status_code
        == 403
    )
    assert (
        client.post("/sheets/commit", json={"report": "a" * 64, "confirmation": "a" * 12}).status_code
        == 403
    )
    with db.tx() as c:
        assert db.one(c, db.users, "operator")["password"].startswith("$argon2id$")
        c.execute(db.sessions.update().values(expires=0))
    assert client.get("/workspace").status_code == 401


def test_limit_and_validation(client):
    for _ in range(20):
        assert client.post("/login", json={}).status_code == 403
    res = client.post("/login", json={})
    assert res.status_code == 429 and res.headers["retry-after"] == "60"
    assert client.post("/reports", content=b"x" * 70_000).status_code == 413


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        ("invoice.xlsm", b"PK\x03\x04"),
        ("formula.xlsx", b"not-a-workbook"),
        ("../file.csv", b"data"),
        ("bad.csv", b"\xff\x00"),
        ("bad.pdf", b"plain text"),
        ("bad.jpg", b"not-jpeg"),
        ("run.exe", b"MZ"),
        ("zero.csv", b""),
    ],
)
def test_file_rejection(name, payload):
    with pytest.raises(tabular.Invalid):
        tabular.validate(name, payload)


def test_file_and_archive_limits():
    with pytest.raises(tabular.Invalid):
        tabular.validate("full.csv", b"x" * (tabular.MAX_BYTES + 1))
    for path, body in [
        ("sheet.xml", b"a" * (tabular.MAX_ARCHIVE + 1)),
        ("xl/vbaProject.bin", b"VBA"),
        ("../unsafe.xml", b"x"),
        ("xl/book.rels", b'<r><l TargetMode="External" /></r>'),
    ]:
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as f:
            f.writestr("[Content_Types].xml", "<Types/>")
            f.writestr("xl/workbook.xml", "<wb/>")
            f.writestr(path, body)
        with pytest.raises(tabular.Invalid):
            tabular.validate("file.xlsx", data.getvalue())


def test_excel_never_runs_formulas():
    data = io.BytesIO()
    book = Workbook()
    book.active.append(["code", "amount"])
    book.active.append(["A", "=1+1"])
    book.save(data)
    blob = tabular.save_blob("price.xlsx", data.getvalue(), "operator")
    with pytest.raises(tabular.Invalid, match="Формулы"):
        tabular.preview(blob, tabular.Profile())


@pytest.mark.parametrize("value", ["=1+1", " +SUM(2)", "\t-9", " @x", "＝2+1", "\ntext", "\ufeff=1"])
def test_export_neutralizes_injection(value):
    assert exports.safe(value).startswith("'")


@pytest.mark.parametrize("case", ["script", "attachment", "pages", "broken"])
def test_active_or_oversize_pdf_is_rejected(case):
    buf = io.BytesIO()
    pdf = PdfWriter()
    pdf.add_blank_page(width=300, height=300)
    if case == "script":
        pdf.add_js("void(0)")
    if case == "attachment":
        pdf.add_attachment("blocked.txt", b"ignored")
    if case == "pages":
        for _ in range(5):
            pdf.add_blank_page(width=300, height=300)
    pdf.write(buf)
    data = buf.getvalue() if case != "broken" else b"%PDF-invalid"
    blob = tabular.save_blob(case + ".pdf", data, "operator")
    with pytest.raises(tabular.Invalid):
        documents.recognize(blob, "operator")


def test_unprocessed_delete_and_guarded_demo_reset(client, monkeypatch):
    login(client)
    key = client.post("/imports", files={"file": ("new.csv", b"raw")}).json()["id"]
    assert client.request("DELETE", "/imports/" + key, json={}).status_code == 200
    assert not (db.ROOT / "blobs" / key).exists()
    with pytest.raises(PermissionError):
        reset_demo.reset("no")
    marker = db.ROOT / "inbox" / "keep.txt"
    marker.write_text("do not delete")
    reset_demo.reset("RESET-DEMO")
    assert marker.is_file()
    monkeypatch.setattr(db, "DEMO", False)
    with pytest.raises(PermissionError):
        reset_demo.reset("RESET-DEMO")
