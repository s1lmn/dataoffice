"""Optional synthetic integration: generate our own report and reopen it in local Calc."""

import csv
import json
import os
import shutil
import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook


def main():
    calc = shutil.which("soffice") or shutil.which("libreoffice")
    if not calc:
        raise SystemExit("Install LibreOffice Calc to run this optional test.")
    with tempfile.TemporaryDirectory(prefix="dataoffice-calc-") as work:
        root = Path(work)
        os.environ.update(DATAOFFICE_HOME=work, DEMO="1", AUTO_SEED="0", DATABASE_URL="")
        from dataoffice import db, exports, fixtures, ledger, tabular

        db.migrate()
        directory = root / "fixtures"
        fixtures.finance(directory)
        for file, kind in [("orders.csv", "orders"), ("bank.csv", "bank")]:
            blob = tabular.save_blob(file, (directory / file).read_bytes(), "test")
            tabular.run_table(blob, tabular.Profile(kind=kind), "test")
        order = "SO-0491"
        with (directory / "bank.csv").open(encoding="utf-8-sig") as source:
            transfer = next(r for r in csv.DictReader(source, delimiter=";") if r["order_id"] == order)
        ledger.reconcile("test")

        def confirm(note):
            with db.engine.connect() as conn:
                item = next(x for x in ledger.register(conn, "orders") if x["code"] == order)
                match = db.one(conn, db.matches, item["id"])
            return ledger.approve(item["id"], match["version"], match["tx_ids"], note, False, "admin")

        def report():
            ref = ledger.report(ledger.Options(tax_pct=6), "admin")
            with db.engine.connect() as conn:
                return db.one(conn, db.reports, ref["report"])

        confirm("Approved synthetic late payment")
        before = report()
        old = exports.export(before, "xlsx", "test")
        new_file = Path(__file__).parents[1] / "docs" / "late-refund.csv"
        blob = tabular.save_blob(new_file.name, new_file.read_bytes(), "test")
        tabular.run_table(blob, tabular.Profile(kind="bank"), "test")
        pending = report()
        assert pending["result"]["summary"]["count"] == 480
        confirm("Reviewed synthetic refund")
        after = report()
        new = exports.export(after, "xlsx", "test")
        bridge = ledger.changes(before, after)
        assert bridge["changed"] == 1
        assert bridge["rows"][0]["code"] == order
        assert bridge["totals"]["profit"] == "-96.00"
        output = root / "roundtrip"
        output.mkdir()
        cmd = [
            calc,
            "-env:UserInstallation=" + (root / "calc-profile").as_uri(),
            "--headless",
            "--norestore",
            "--nofirststartwizard",
            "--convert-to",
            "xlsx",
            "--outdir",
            str(output),
        ]
        files = [root / "exports" / artifact["file"] for artifact in (old, new)]
        subprocess.run([*cmd, *map(str, files)], timeout=90, check=True, capture_output=True)
        proof = {
            "profile": "Local real • LibreOffice Calc, synthetic Paper Lab, SQLite, no Google API",
            "engine": subprocess.check_output([calc, "--version"], text=True, timeout=15).strip(),
            "transfer": transfer,
            "pending_orders": 480,
            "delta": bridge["rows"][0],
            "snapshots": [],
        }
        for snapshot, original, artifact in zip([before, after], files, [old, new], strict=True):
            assert db.digest(original.read_bytes()) == artifact["sha256"]
            book = load_workbook(output / original.name, read_only=True, data_only=True)
            assert book.sheetnames == ["Итоги", "Заказы", "Операции", "Исключения", "Источники"]
            results = snapshot["result"]
            calculated = dict(book["Итоги"].values)
            checks = ("gross", "refunds", "net", "cost", "tax", "fee", "profit")
            for key in checks:
                assert Decimal(str(calculated[exports.LABELS[key]])) == Decimal(results["summary"][key])
            orders = list(book["Заказы"].values)[1:]
            assert len(orders) == 481
            for values, reference in zip(orders, results["entries"], strict=True):
                assert values[0] == reference["code"] and values[-1] == reference["id"]
                assert Decimal(str(values[12])) == Decimal(reference["profit"])
            bank = list(book["Операции"].values)[1:]
            for values, reference in zip(bank, results["transactions"], strict=True):
                assert values[1] == reference["code"] and values[-1] == reference["id"]
                assert Decimal(str(values[5])) == Decimal(reference["amount"])
            proof["snapshots"].append(
                {
                    "report_id": snapshot["id"],
                    "sheets": len(book.sheetnames),
                    "totals_checked": len(checks),
                    "orders_checked": len(orders),
                    "operations_checked": len(bank),
                    "original_intact": True,
                    "sample": next(x for x in results["entries"] if x["code"] == order),
                }
            )
            book.close()
        print(json.dumps(proof, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
