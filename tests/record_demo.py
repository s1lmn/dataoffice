"""Optional real browser screencast with Russian captions. No external services or fixture edits."""

import subprocess
import time
from pathlib import Path

import sqlalchemy as sa
from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright

from tests.browser import chromium, local_server


def record(page, url, temp):
    expect.set_options(timeout=20_000)
    page.set_default_timeout(15000)
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(url, wait_until="networkidle")
    page.evaluate("""() => {
      const strip = document.createElement("div");
      strip.id="demo-caption";
      strip.style.cssText="position:fixed;left:0;bottom:0;width:100%;height:66px;background:#254b80;color:#fff;display:flex;align-items:center;justify-content:center;z-index:500;font:600 19px system-ui,sans-serif;pointer-events:none";
      document.body.append(strip);
    }""")

    def caption(message, duration):
        page.evaluate("msg => document.querySelector('#demo-caption').textContent=msg", message)
        # These holds pace the screen recording so the viewer can read each caption.
        page.wait_for_timeout(round(duration * 1000))

    def nav(name):
        page.locator("nav").get_by_text(name, exact=False).first.click()

    def click(label):
        page.get_by_role("button", name=label, exact=True).click()

    caption("DataOffice   /   Локальная сверка реестров и документов   ·   Синтетические данные", 3.5)
    click("Открыть рабочую область")
    expect(page.locator(".bar")).to_have_count(28)
    caption("Уже загружены 20 прайсов, заказы, банковская выписка и 30 счетов.", 4.2)
    nav("Импорт")
    caption("SHA-256 выявляет повторную загрузку. Каждая строка принята или отмечена как исключение.", 4)
    page.locator("tr", has_text="vendor_20.xlsx").get_by_text("Сопоставить").click()
    expect(page.locator(".before")).to_be_visible()
    caption("Профиль хранит лист, заголовок и соответствие колонок.", 3.4)
    page.locator(".before").scroll_into_view_if_needed()
    page.evaluate("window.scrollTo({top:document.body.scrollHeight,behavior:'smooth'})")
    caption("Верхняя строка ячейки — исходник. Под ней нормализованная дата, валюта и сумма.", 3.9)
    nav("Качество данных")
    expect(page.locator("tr", has_text="vendor_01.csv").first).to_be_visible()
    caption("Из 10 000 товарных строк 100 требуют проверки. Дубль банка учитывается отдельно.", 4.4)
    page.locator("tr", has_text="vendor_01.csv").first.get_by_text("Источник").click()
    expect(page.locator("dialog")).to_be_visible()
    page.wait_for_timeout(2900)
    page.keyboard.press("Escape")
    nav("Документы")
    picker = page.get_by_role("combobox", name="Документ", exact=True)
    picker.select_option(value=picker.locator("option", has_text="hard_22.pdf").get_attribute("value"))
    expect(page.locator(".preview h3")).to_have_text("hard_22.pdf")
    page.get_by_label("Номер счёта", exact=True).focus()
    caption("Скан с печатью. Выбор поля показывает его координаты на оригинале.", 4)
    amount = page.get_by_label("Сумма", exact=True)
    amount.focus()
    caption("Итог плохо виден. Не подставляем догадку вместо значения.", 3.6)
    amount.fill("")
    amount.press_sequentially("1901,50", delay=140)
    page.get_by_label("Позиции", exact=True).fill("Paper kit x 1 500.00\nColor set x 1 1401.50")
    page.get_by_placeholder("Например, уточнена сумма").press_sequentially("Проверено по скану", delay=90)
    caption("Оператор сверяет сумму с позициями и фиксирует основание исправления.", 3)
    click("Подтвердить")
    page.wait_for_timeout(1400)
    click("Данные проверены")
    expect(page.locator(".fields .badge")).to_have_text("Подтверждено")
    caption("Запись в журнале не является платежом или юридическим подтверждением.", 3.1)
    nav("Сверка")
    expect(page.locator("tbody tr").first).to_be_visible()
    caption("Из 500 заказов 480 сверены автоматически. Частичные оплаты оставлены на проверку.", 4)
    click("Спорные · 5")
    caption("У пяти заказов дата оплаты выходит за установленное окно.", 3.5)
    click("SO-0491")
    page.get_by_placeholder("Почему допустимо расхождение?").press_sequentially(
        "Согласована поздняя оплата", delay=70
    )
    page.wait_for_timeout(2200)
    click("Подтвердить связь")
    expect(page.get_by_role("button", name="Спорные · 4")).to_be_visible()
    caption("Контролёр подтвердил связь. Повторное распределение той же операции запрещено.", 3.6)
    nav("Отчёты")
    click("Сформировать")
    expect(page.locator(".bottom-grid")).to_contain_text("Заказов: 481")
    caption("Новый снимок учитывает решение, комиссии, возвраты и налоговое допущение 6%.", 4.3)
    page.get_by_role("main").get_by_role("button", name="Экспорт", exact=True).click()
    page.locator("section.export", has_text="Отчёт Excel").get_by_role("button").click()
    expect(page.get_by_role("link", name="Скачать XLSX")).to_be_visible()
    caption("Формируем Excel с заказами, операциями, исключениями и источниками.", 3.8)
    with page.expect_download() as download:
        page.get_by_role("link", name="Скачать XLSX").click()
    download.value.save_as(temp / "download.xlsx")
    with (temp / "download.xlsx").open("rb") as f:
        book = load_workbook(f, read_only=True)
        assert len(book.sheetnames) == 5 and book["Заказы"].max_row == 482
        book.close()
    caption("Проверка скачанного XLSX: 5 листов, 481 заказ и привязка к исходным строкам.", 4)


if __name__ == "__main__":
    with local_server() as (url, folder):
        from dataoffice import db

        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            with db.engine.connect() as conn:
                if conn.scalar(sa.select(sa.func.count()).select_from(db.docs)) == 30:
                    break
            time.sleep(0.4)
        else:
            raise RuntimeError("Demo is not ready")
        with sync_playwright() as pw:
            browser = chromium(pw)
            size = {"width": 1440, "height": 1024}
            context = browser.new_context(
                viewport=size, record_video_dir=folder, record_video_size=size, locale="ru-RU"
            )
            page = context.new_page()
            try:
                record(page, url, folder)
            finally:
                context.close()
                browser.close()
            raw = str(page.video.path())
            stamps = subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "packet=pts_time",
                    "-of",
                    "csv=p=0",
                    raw,
                ],
                text=True,
            ).splitlines()
            # The captions pace the interaction. Scale a slow recording to <=80s;
            # encoding duration is not a measured task time.
            pacing = min(1.0, 79.9 / max(float(t) for t in stamps if t and t != "N/A"))
            subprocess.run(
                [
                    "ffmpeg",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    raw,
                    "-vf",
                    f"setpts={pacing:.6f}*PTS,fps=25",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-threads",
                    "3",
                    "-crf",
                    "19",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    "docs/demo.mp4",
                ],
                check=True,
            )
            print(Path("docs/demo.mp4").stat().st_size, "bytes")
