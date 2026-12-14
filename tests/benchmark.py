"""DO-A1..A6 reproducible full-corpus check. Requires a fresh DB scoped only to this benchmark."""

import json
import os
import platform
import subprocess
import tempfile
import time
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path

import sqlalchemy as sa
from openpyxl import load_workbook


def run(folder):
    os.environ.update(
        DATAOFFICE_HOME=folder,
        DEMO="1",
        AUTO_SEED="0",
        DATABASE_URL=os.getenv("BENCHMARK_DATABASE_URL", ""),
    )
    from dataoffice import db, documents, exports, fixtures, ledger, sheets, tabular

    if sa.inspect(db.engine).get_table_names():
        raise RuntimeError("Use an empty isolated benchmark database")
    db.migrate()
    corpus = Path(folder) / "fixtures"
    fixtures.generate(corpus)
    clock = time.perf_counter
    results = {
        "runtime": {
            "python": platform.python_version(),
            "system": platform.system(),
            "tesseract": subprocess.check_output(["tesseract", "--version"]).decode().splitlines()[0],
            "database": db.engine.dialect.name,
            "pandas": version("pandas"),
            "openpyxl": version("openpyxl"),
            "pypdf": version("pypdf"),
            "pillow": version("pillow"),
        }
    }

    def import_one(path, kind):
        f = tabular.save_blob(path.name, path.read_bytes(), "benchmark")
        return tabular.run_table(f, tabular.Profile(kind=kind), "benchmark")

    start = clock()
    prices = [import_one(p, "catalog") for p in sorted(corpus.glob("vendor_*"))]
    elapsed = clock() - start
    accepted = sum(p["good"] for p in prices)
    rejected = sum(p["bad"] for p in prices)
    assert (len(prices), accepted, rejected) == (20, 9900, 100)
    assert elapsed <= 60
    results["DO-A1"] = {
        "suppliers": len(prices),
        "accepted": accepted,
        "rejected": rejected,
        "wall_seconds": round(elapsed, 3),
    }
    orders = import_one(corpus / "orders.csv", "orders")
    bank = import_one(corpus / "bank.csv", "bank")
    assert (orders["good"], bank["good"], bank["bad"]) == (500, 549, 1)
    counts = ledger.reconcile("benchmark")
    truth = json.loads((corpus / "reference.json").read_text(encoding="utf8"))
    with db.engine.connect() as c:
        matches = db.many(c, sa.select(db.matches, db.records.c.code).join(db.records))
        transactions = {row["id"]: row for row in ledger.register(c, "bank")}
        allocations = db.many(c, sa.select(db.allocs))
    by_order = {m["order_id"]: [] for m in matches}
    for row in allocations:
        transfer = transactions[row["tx_id"]]
        assert 0 < row["amount"] <= transfer["amount"]
        by_order[row["match_id"]].append(transfer["code"])
    for match in matches:
        expected = truth["orders"][match["code"]]
        assert match["state"] == expected["state"]
        assert match["paid"] == Decimal(expected["paid"])
        assert match["refunds"] == Decimal(expected["refund"])
        assert sorted(by_order[match["id"]]) == sorted(expected["allocated"])
    assert len(matches) == 500 and len(allocations) == len({t["tx_id"] for t in allocations}) == 530
    results["DO-A2"] = {
        "orders": len(matches),
        "unique_allocations": len(allocations),
        "bank_rows": 550,
        "duplicate_bank_rows": bank["bad"],
        "states": counts,
    }
    opts = ledger.Options(tax_pct=6)
    first = ledger.report(opts, "benchmark")
    for kind in ("orders", "bank"):
        assert import_one(corpus / (kind + ".csv"), kind)["reused"]
    second = ledger.report(opts, "benchmark")
    assert first == second
    results["DO-A4"] = {"report_id": first["report"], "summary": first["summary"], "replay": "identical"}
    with db.engine.connect() as c:
        snap = db.one(c, db.reports, first["report"])
    artifact = exports.export(snap, "xlsx", "benchmark")
    book = load_workbook(db.ROOT / "exports" / artifact["file"], read_only=True)
    summary = dict(book["Итоги"].values)
    for k in ("gross", "refunds", "net", "cost", "fee", "tax", "profit"):
        assert Decimal(str(summary[exports.LABELS[k]])) == Decimal(first["summary"][k])
    assert book["Заказы"].max_row == 481 and book["Операции"].max_row == 531
    for row, ref in zip(list(book["Заказы"].values)[1:], snap["result"]["entries"], strict=True):
        assert row[0] == ref["code"] and row[-1] == ref["id"]
        assert Decimal(str(row[12])) == Decimal(ref["profit"])
    results["DO-A5"] = {
        "xlsx_totals_matched": 7,
        "detail_rows_matched": book["Заказы"].max_row - 1,
        "tabs": len(book.sheetnames),
    }
    book.close()
    plan = sheets.preview(snap)
    assert plan["dry_run"] and plan["mode"] == "Simulator"
    verified = sheets.commit(snap, plan["confirmation"], "admin")
    assert verified == sheets.commit(snap, plan["confirmation"], "admin")
    results["DO-A6"] = verified
    docs = {}
    for group in ("text", "scan", "hard"):
        ok = known = marked = 0
        start = clock()
        paths = sorted(corpus.glob(group + "_*.pdf"))
        for p in paths:
            blob = tabular.save_blob(p.name, p.read_bytes(), "benchmark")
            documents.recognize(blob, "benchmark")
            with db.engine.connect() as c:
                doc = db.one(c, db.docs, blob["id"])
            marked += int(any(v["uncertain"] for v in doc["fields"].values()))
            for key in ("number", "date", "amount"):
                val = doc["fields"][key]["value"]
                known += int(bool(val))
                ok += int(val == truth["documents"][p.name][key])
        n = len(paths) * 3
        docs[group] = {
            "documents": len(paths),
            "recognized": known,
            "correct": ok,
            "target_fields": n,
            "precision": round(ok / known, 4) if known else None,
            "recall": round(ok / n, 4),
            "flagged_documents": marked,
            "wall_seconds": round(clock() - start, 3),
            "reader": doc["engine"],
        }
        if group != "hard":
            assert ok / n >= 0.95
    results["DO-A3"] = docs
    db.engine.dispose()
    return results


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="do-benchmark-") as tmp:
        print(json.dumps(run(tmp), ensure_ascii=False, indent=2))
