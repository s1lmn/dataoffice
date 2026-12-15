"""Browser acceptance against a fresh local demo. No production URLs, logins, or storage."""

import argparse
import os
import socket
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import uvicorn
from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright


@contextmanager
def local_server():
    with tempfile.TemporaryDirectory(prefix="dataoffice-e2e-") as temp:
        os.environ.update(
            DATAOFFICE_HOME=temp,
            DATABASE_URL="",
            AUTO_SEED="1",
            DEMO="1",
            WATCH_SECONDS="0",
            SECURE_COOKIE="0",
        )
        for key in ("ADMIN_PASSWORD", "VIEWER_PASSWORD", "OPERATOR_PASSWORD"):
            os.environ.pop(key, None)
        from dataoffice.api import WEB, app

        if not (WEB / "index.html").is_file():
            raise RuntimeError("Build web/ before running the browser check")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            cfg = uvicorn.Config(app, log_level="warning", access_log=False)
            server = uvicorn.Server(cfg)
            thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            thread.start()
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            try:
                yield "http://127.0.0.1:" + str(listener.getsockname()[1]), Path(temp)
            finally:
                server.should_exit = True
                thread.join(60)


def chromium(playwright):
    executable = os.getenv("CHROMIUM_PATH")
    args = ["--disable-dev-shm-usage"]
    if os.getenv("CHROMIUM_SINGLE_PROCESS"):
        args += ["--single-process", "--no-zygote"]
    return playwright.chromium.launch(executable_path=executable or None, headless=True, args=args)


def exercise(page, url, temp, capture):
    expect.set_options(timeout=20_000)
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("dialog", lambda dialog: dialog.accept())
    page.set_default_timeout(12_000)
    page.goto(url, wait_until="networkidle")

    def btn(label):
        return page.get_by_role("button", name=label, exact=True)

    def nav(name):
        page.locator("nav").get_by_text(name, exact=False).first.click()

    def shot(name):
        page.evaluate("document.fonts.ready")
        if capture:
            page.screenshot(
                path=Path(os.environ.get("SCREENSHOTS", "docs/screenshots")) / (name + ".png")
            )

    def width():
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.url

    btn("Открыть рабочую область").click()
    expect(page.get_by_text("Обзор операций")).to_be_visible()
    expect(page.locator(".metric").last.locator("strong")).to_have_text("30", timeout=150_000)
    expect(page.locator(".reconciliation-progress strong")).to_have_text("96%")
    expect(page.locator(".bar")).to_have_count(28)
    shot("01-overview")
    nav("Импорт")
    upload = page.get_by_label("Файлы для импорта")
    payload = (
        b"info;our export\nsku;when;ccy;price;product;party\n"
        b"NEW-001;24.11.2026;RUB;125,50;Gift set;Pine\n"
        b"NEW-002;31.11.2026;RUB;99;Box;Pine\n"
    )
    upload.set_input_files({"name": "a-new.csv", "mimeType": "text/csv", "buffer": payload})
    expect(page.locator(".upload-result")).to_contain_text("готов к сопоставлению")
    page.locator("tr", has_text="a-new.csv").get_by_text("Сопоставить").click()
    page.get_by_label("Строка заголовков").fill("2")
    page.get_by_role("combobox", name="Номер", exact=True).select_option("sku")
    page.get_by_role("combobox", name="Дата", exact=True).select_option("when")
    expect(page.locator(".before")).to_contain_text("2026-11-24")
    page.get_by_placeholder("Мой профиль").fill("Другой формат")
    btn("Сохранить").click()
    expect(page.get_by_text("Версия профиля сохранена")).to_be_visible()
    btn("Обработать файл").click()
    expect(page.locator(".message")).to_contain_text("принято: 1, исключений: 1")
    nav("Качество данных")
    issue = page.locator("tr", has_text="a-new.csv")
    issue.get_by_text("Источник").click()
    expect(page.locator("dialog")).to_contain_text("31.11.2026")
    page.keyboard.press("Escape")
    issue.get_by_text("Исправить").click()
    page.get_by_label("when", exact=True).fill("30.11.2026")
    btn("Проверить и принять").click()
    expect(page.get_by_text("Строка принята в реестр")).to_be_visible()
    expect(issue).to_have_count(0)
    nav("Документы")
    picker = page.get_by_role("combobox", name="Документ", exact=True)
    item = picker.locator("option", has_text="hard_22.pdf")
    picker.select_option(value=item.get_attribute("value"))
    expect(page.locator(".preview h3")).to_have_text("hard_22.pdf")
    expect(page.locator(".paper img")).to_be_visible()
    page.locator(".paper img").evaluate("el=>el.decode()")
    page.get_by_label("Номер счёта", exact=True).focus()
    shot("02-document")
    t1 = time.monotonic()
    # A browser-side tester may consult the fixture invoice. No expected values go into the parser.
    for label, value in [
        ("Номер счёта", "INV-2521"),
        ("Дата", "2026-11-22"),
        ("Контрагент", "Polar Loom"),
        ("Валюта", "RUB"),
        ("Сумма", "1901.50"),
        ("Позиции", "Paper kit x 1 500.00\nColor set x 1 1401.50"),
    ]:
        page.get_by_label(label, exact=True).fill(value)
    page.get_by_placeholder("Например, уточнена сумма").fill("Сумма проверена по скану")
    btn("Подтвердить").click()
    btn("Данные проверены").click()
    expect(page.locator(".fields .badge")).to_have_text("Подтверждено")
    print(f"Automated edit and confirmation (not a human measurement): {time.monotonic() - t1:.3f}s")
    expect(page.locator(".history summary")).to_contain_text("Сумма проверена по скану")
    nav("Сверка")
    page.get_by_role("button", name="Спорные · 5").click()
    btn("SO-0491").click()
    expect(page.locator("dialog")).to_contain_text("Дата вне окна сверки")
    shot("03-review")
    page.get_by_placeholder("Почему допустимо расхождение?").fill("Подтверждена более поздняя оплата")
    btn("Подтвердить связь").click()
    expect(page.locator("dialog")).to_have_count(0)
    expect(page.get_by_role("button", name="Спорные · 4")).to_be_visible()
    nav("Отчёты")
    page.get_by_label("Налог, % · оценка").fill("6")
    btn("Сформировать").click()
    expect(page.locator(".bottom-grid")).to_contain_text("Заказов: 481")
    expect(page.locator(".bottom-grid")).to_contain_text("налог 6%")
    first_report = page.get_by_role("combobox", name="Снимок отчёта").input_value()
    shot("04-report")
    page.get_by_role("main").get_by_role("button", name="Экспорт", exact=True).click()
    page.locator("section.export", has_text="Отчёт Excel").get_by_role("button").click()
    with page.expect_download() as download_info:
        page.get_by_role("link", name="Скачать XLSX").click()
    file = temp / "financial.xlsx"
    download_info.value.save_as(file)
    book = load_workbook(file, read_only=True)
    assert book["Заказы"].max_row == 482
    book.close()
    btn("Предпросмотр Sheets").click()
    dialog = page.locator("dialog")
    code = dialog.locator("label").inner_text().strip().split()[-1]
    dialog.get_by_role("textbox").fill(code)
    btn("Проверить в симуляторе").click()
    expect(page.get_by_text("Диапазон прочитан обратно, значения совпали")).to_be_visible()
    # Import a new refund after a late payment was already accepted by hand.
    nav("Импорт")
    upload.set_input_files(Path(__file__).parents[1] / "docs" / "late-refund.csv")
    expect(page.locator(".upload-result")).to_contain_text("готов к сопоставлению")
    page.locator("tr", has_text="late-refund.csv").get_by_text("Сопоставить").click()
    page.get_by_role("combobox", name="Назначение", exact=True).select_option("bank")
    expect(page.locator(".before")).to_contain_text("RF-0491")
    btn("Обработать файл").click()
    expect(page.locator(".message")).to_contain_text("принято: 1, исключений: 0")
    nav("Сверка")
    btn("Сверить заново").click()
    btn("Повторная проверка · 1").click()
    btn("SO-0491").click()
    expect(page.locator("dialog")).to_contain_text("Заказ исключён из нового отчёта")
    expect(page.locator("dialog .transfer")).to_have_count(2)
    expect(page.locator("dialog")).to_contain_text("RF-0491")
    shot("06-late-refund")
    page.get_by_placeholder("Почему допустимо расхождение?").fill("Сверены оплата и возврат 100 ₽")
    btn("Подтвердить связь").click()
    expect(page.locator("dialog")).to_have_count(0)
    expect(btn("Повторная проверка · 1")).to_have_count(0)
    nav("Отчёты")
    page.get_by_label("Налог, % · оценка").fill("6")
    btn("Сформировать").click()
    selector = page.get_by_role("combobox", name="Снимок отчёта")
    expect(selector).not_to_have_value(first_report)
    page.get_by_label("Сравнить с другим снимком").select_option(first_report)
    btn("Сравнить").click()
    bridge = page.get_by_role("region", name="Изменения по заказам")
    expect(bridge).to_contain_text("RF-0491")
    expect(bridge.locator("tbody tr")).to_have_count(1)
    expect(bridge).to_contain_text("SO-0491")
    expect(bridge).to_contain_text("-96 ₽")
    bridge.get_by_text("Расчёт", exact=True).click()
    expect(bridge).to_contain_text("Возвраты: 100 ₽")
    bridge.scroll_into_view_if_needed()
    shot("07-snapshot-bridge")
    bridge.get_by_text("Источник", exact=True).click()
    expect(page.locator("dialog")).to_contain_text("SO-0491")
    page.keyboard.press("Escape")
    print("Late refund: held, reviewed, confirmed, explained down to source row")
    page.set_viewport_size({"width": 375, "height": 812})
    for name in [
        "Обзор",
        "Импорт",
        "Сопоставление",
        "Качество данных",
        "Документы",
        "Сверка",
        "Отчёты",
        "Экспорт",
        "Журнал",
    ]:
        btn("Меню").click()
        nav(name)
        page.wait_for_timeout(290)
        width()
        if name == "Обзор":
            shot("05-mobile")
    btn("Меню").click()
    btn("Выйти").click()
    page.get_by_text("Наблюдатель", exact=True).click()
    btn("Открыть рабочую область").click()
    expect(page.get_by_text("Обзор операций")).to_be_visible()
    expect(btn("Импортировать")).to_have_count(0)
    assert not errors, errors


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("--screenshots", action="store_true")
    opts = arg.parse_args()
    with local_server() as (site, temp), sync_playwright() as pw:
        browser = chromium(pw)
        page = browser.new_page(viewport={"width": 1440, "height": 940}, locale="ru-RU")
        try:
            exercise(page, site, temp, opts.screenshots)
            print("Browser acceptance: PASS · Chromium", browser.version)
        except Exception:
            Path(".state").mkdir(exist_ok=True)
            page.screenshot(path=".state/browser-failure.png")
            raise
        finally:
            browser.close()
