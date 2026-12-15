# DataOffice · spreadsheet and invoice reconciliation

**[Open the public demo](https://egor-ivanov-demo-lab.s1lm3n.chatgpt.site/dataoffice/index.html)** · Synthetic data, browser-local reset, no connection to production systems.

A local, single-tenant workspace for reconciling supplier price lists, order registers and bank entries with auditable source rows. Review uncertain OCR fields next to a rasterized invoice, explain an ambiguous payment match, then export a versioned Excel report. The demo is synthetic and the interface is in Russian.

**Try it in under a minute:** download [public-demo](public-demo/) and open [index.html](public-demo/index.html). Switch to EN. Add a refund, try to confirm without accounting for it, then include it and compare the two snapshots. This is a fixed browser exercise, not a live payment or upload endpoint.

**Why did a ₽100 refund cut contribution by ₽96?** Another ₽2 fee and a ₽6 reduction in estimated tax moved one order from ₽718.07 to ₽622.07. The [comparison panel](docs/screenshots/07-snapshot-bridge.png) traces the adjustment to the source row. Offsetting changes still show up even when totals match. In a separate [LibreOffice Calc check](docs/calc-roundtrip.json), both workbooks were re-saved and compared against 481 orders, 7 totals and 531 / 532 bank entries. No customer data or online spreadsheet credentials were used.

**Try a failure case:** Accept the disputed date on SO-0491, generate a report, import [this synthetic refund](docs/late-refund.csv) as a bank file and reconcile again. [The controller sees a reopened case](docs/screenshots/06-late-refund.png). Its original transfer stays reserved, the next report excludes the order until review, and the historical XLSX stays intact. [Regression with export checks](tests/test_flow.py) · [CI](https://github.com/s1lmn/dataoffice/actions/workflows/ci.yml).

- Start with `docker compose up --build` (PostgreSQL) or `./run.sh` (SQLite; Linux, Python 3.12, Node.js ≥22, Tesseract 5, English/Russian models and DejaVu fonts).
- Open [localhost:8030](http://127.0.0.1:8030). Select **Контролёр** (controller) and **Открыть рабочую область**. Wait for 30 invoices to load in the background.
- **Импорт** upload → **Сопоставление** map → **Качество данных** resolve issues → **Документы** review OCR → **Сверка** reconcile → **Отчёты** compare snapshots → **Экспорт** download.
- `python -m pytest -q`, `python -m tests.benchmark`, `python -m tests.browser`. See [setup](README.md) and [measured results](TEST_REPORT.md).

The fixed test corpus accounts for all 10,000 catalog rows and checks allocation totals and matching status on 500 orders. Number/date/total exact match was 60/60 on clean invoices and 16/30 on challenging scans. These are local test results, **not** production claims. Financial assumptions are estimates only.

Google Sheets defaults to an offline simulator. The separate v4 adapter has contract tests but no live credentials were used. Never expose this local demo or use customer material. No payment, filing or legal validation features.

[Annotated demo](docs/demo.mp4) · [Architecture](ARCHITECTURE.md) · [Security](SECURITY.md) · [Known limitations](LIMITATIONS.md)
