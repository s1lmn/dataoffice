# Матрица приёмки

| ID | Реализация | Проверка |
|---|---|---|
| DO-01 | `tabular.validate/save_blob`, `worker.py`, страницы импорта и журнала | test_security: неверные файлы, лимиты, формулы; test_flow: повтор и отмена; browser |
| DO-02 | Profile, mapping_for, read_table, preview, Mapping | test_sheet_header_type_profile_and_replay, browser: CSV с заголовком на строке 2 |
| DO-03 | normalize, quality_issue, correct_issue, source_row | test_amount_and_date_rules, test_sheet_header_type_profile_and_replay, DO-A1 |
| DO-04 | parser_child, documents.extract, локальные pypdf/PDFium/Tesseract | test_image_with_unknown_fields, test_active_or_oversize_pdf_is_rejected, DO-A3 |
| DO-05 | Documents, версионная карточка, серверный review, журнал с до/после | test_pdf_review_version_and_history, browser: hard_22.pdf |
| DO-06 | ledger.classify, rebuild, approve, allocation, Matches | test_manual_approval_and_prevent_double_spend, DO-A2 |
| DO-07 | ledger.snapshot/report, фильтры и ручные допущения | test_ledger_rounding_and_scenario_is_not_additive, DO-A4 |
| DO-08 | exports.workbook/export/registry, XLSX и CSV | test_full_export_and_api_no_formula, test_export_neutralizes_injection, DO-A5 |
| DO-09 | sheets.preview, simulate, TestBook, atomic addSheet + updateCells и read-back | test_sheets.py, browser, DO-A6. Без реальных ключей — Adapter unverified |
| DO-10 | save_profile, watch-folder, повтор импорта, compare | test_scheduler_and_idempotence, test_sheet_header_type_profile_and_replay, test_ledger_rounding_and_scenario_is_not_additive |
| DO-11 | decision_basis, refresh_review, ручное решение после возврата | test_late_refund_blocks_stale_review_and_preserves_old_xlsx, test_rejected_order_reopens_only_when_evidence_changes и браузерный импорт late-refund.csv |
| Auth | Argon2id, токен сессии, CSRF, разграничение прав | test_login_role_csrf_expiry_and_logout, проверка viewer в браузере |
| Изоляция | квоты, защитный subprocess, адреса не поступают от клиента, demo reset | test_file_and_archive_limits, test_unprocessed_delete_and_guarded_demo_reset, test_active_or_oversize_pdf_is_rejected |
| Интерфейс | Next.js, типизированные компоненты, словарь ru, девять разделов | npm run lint, npm run typecheck, npm run build, tests.browser при 1440 и 375 px |
| Повторяемость | fixtures.generate, benchmark, CI, run.sh, Compose, OpenAPI | [Протокол и остаточные риски](TEST_REPORT.md) |

Проверки DO-A1…DO-A6 запускаются одной командой `python -m tests.benchmark`. Тесты с именами test_* запускаются через pytest. Вся выборка заново генерируется локально, а JSON-эталон читается только проверяющим кодом. Подробности по поведению и границам реализации: [ADR](ARCHITECTURE.md), [ограничения](LIMITATIONS.md).
