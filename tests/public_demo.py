"""Browser-only showcase: exercise every control offline and check per-tab state."""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from tests.browser import chromium


def run():
    url = (Path(__file__).parents[1] / "public-demo/index.html").resolve().as_uri()
    with sync_playwright() as pw:
        browser = chromium(pw)
        for width in (1440, 375):
            page = browser.new_page(viewport={"width": width, "height": 920})
            errors, external = [], []
            page.on("pageerror", lambda exc, errors=errors: errors.append(str(exc)))
            page.on(
                "request",
                lambda r, external=external: (
                    external.append(r.url) if not r.url.startswith("file:") else None
                ),
            )

            def action(key, page=page):
                page.locator(f'[data-action="{key}"]').click()

            def check(page=page):
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            page.goto(url)
            for lang in ("ru", "en"):
                if lang == "en":
                    page.locator("#lang").click()
                expect(page.locator("html")).to_have_attribute("lang", lang)
                expect(page.locator(".result b")).to_contain_text("718")
                check()
                for summary in page.locator("summary").all():
                    summary.click()
                    check()
                action("import")
                page.locator("details.refund summary").click()
                check()
                action("confirm")
                expect(page.locator("#status")).to_have_attribute("data-mode", "error")
                action("original")
                expect(page.locator(".result b")).to_contain_text("718")
                action("latest")
                expect(page.locator(".result b")).to_have_count(0)
                page.locator("#refundCheck").check()
                action("confirm")
                expect(page.locator("#status")).to_have_attribute("data-mode", "ok")
                expect(page.locator(".result b")).to_contain_text("622")
                check()
                action("original")
                expect(page.locator(".result b")).to_contain_text("718")
                action("latest")
                expect(page.locator("#totals")).to_contain_text("-96")
                expect(page.locator("details.refund")).to_have_count(1)
                page.locator("#reset").click()
                expect(page.locator("details.refund")).to_have_count(0)
            action("import")
            page.reload()
            expect(page.locator("details.refund")).to_have_count(0)
            assert not errors and not external, (errors, external)
            page.close()
        browser.close()
        print("PASS: RU/EN · 1440/375 · sources, refund guard, approval, snapshots, reset, no network")


if __name__ == "__main__":
    run()
