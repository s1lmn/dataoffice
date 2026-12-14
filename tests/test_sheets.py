from unittest.mock import Mock

import pytest
import requests

from dataoffice import db, ledger, sheets, tabular


def report():
    ref = ledger.report(ledger.Options(), "admin")
    with db.engine.connect() as c:
        return db.one(c, db.reports, ref["report"])


def test_simulator_cannot_write_when_demo_or_unconfirmed(monkeypatch):
    monkeypatch.setenv("SHEETS_WRITE", "TEST_ONLY")
    monkeypatch.setenv("SHEETS_TEST_ID", "x" * 40)
    monkeypatch.setenv("SHEETS_KEY_FILE", "missing-file")
    assert not sheets.enabled()
    r = report()
    p = sheets.preview(r)
    assert p["dry_run"] and p["mode"] == "Simulator"
    with pytest.raises(tabular.Invalid):
        sheets.commit(r, "unapproved", "admin")
    with db.engine.connect() as c:
        assert not db.exists(c, db.simulator, p["title"])
    result = sheets.commit(r, p["confirmation"], "admin")
    assert result["verified"] and result["mode"] == "Simulator"
    assert sheets.commit(r, p["confirmation"], "admin") == result
    with db.tx() as c:
        c.execute(db.simulator.update().values(cells=[["outside", "value"]]))
    with pytest.raises(tabular.Invalid):
        sheets.commit(r, p["confirmation"], "admin")


def book():
    conn = object.__new__(sheets.TestBook)
    conn.url = "https://sheets.googleapis.com/v4/spreadsheets/dummy"
    conn.http = Mock()
    return conn


def response(code, body):
    res = Mock(status_code=code, headers={})
    res.json.return_value = body
    return res


def test_batch_contract_readback_and_retry_after(monkeypatch):
    conn = book()
    p = sheets.plan(report())
    metadata = {"sheets": [{"properties": {"title": "DATAOFFICE_TEST_ONLY", "sheetId": 8}}]}
    wait = Mock()
    monkeypatch.setattr(sheets.time, "sleep", wait)
    throttled = response(429, {})
    throttled.headers["Retry-After"] = "2"
    conn.http.get.side_effect = [
        throttled,
        response(200, metadata),
        response(200, {"values": p["cells"]}),
    ]
    conn.http.post.side_effect = requests.Timeout()
    assert conn.write_checked(p)["verified"]
    wait.assert_called_once_with(2)
    conn.http.post.assert_called_once()
    payload = conn.http.post.call_args.kwargs["json"]["requests"]
    assert payload[0]["addSheet"]["properties"]["sheetId"] == p["sheet_id"]
    assert payload[1]["updateCells"]["start"]["sheetId"] == p["sheet_id"]
    assert payload[1]["updateCells"]["fields"] == "userEnteredValue"
    assert "formulaValue" not in str(payload)


def test_never_overwrites_or_claims_unknown_write():
    conn = book()
    p = sheets.plan(report())
    missing = {"sheets": []}
    existing = {
        "sheets": [
            {"properties": {"title": "DATAOFFICE_TEST_ONLY", "sheetId": 3}},
            {"properties": {"title": p["title"], "sheetId": p["sheet_id"]}},
        ]
    }
    conn.http.get.side_effect = [
        response(200, missing),
        response(200, existing),
        response(200, {"values": []}),
    ]
    for _ in range(2):
        with pytest.raises(tabular.Invalid):
            conn.write_checked(p)
    conn.http.post.assert_not_called()
    existing["sheets"].pop()
    conn.http.get.side_effect = [response(200, existing), response(200, {"values": []})]
    conn.http.post.side_effect = requests.Timeout()
    with pytest.raises(tabular.Invalid):
        conn.write_checked(p)
    conn.http.post.assert_called_once()
