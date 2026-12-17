"""Save four 1600 × 1000 views of the running Streamlit sample."""

import argparse

from playwright.sync_api import Locator, Page, expect, sync_playwright

from demo_sample import ROOT, TARGET

IMAGES = ROOT / "docs/img"
SIZE = {"width": 1600, "height": 1000}


class SampleApp:
    """Use the same Streamlit controls for stills and the narrated tour."""

    def __init__(self, page: Page) -> None:
        self.page = page
        page.add_style_tag(content="""
            [data-testid="stToolbar"], [data-testid="stDecoration"] {
                visibility: hidden;
            }
        """)
        self.main = page.get_by_test_id("stMain")
        self.sidebar = page.get_by_test_id("stSidebarContent")
        charts = self.main.get_by_test_id("stPlotlyChart")
        expect(charts).to_have_count(2, timeout=30_000)
        charts.first.locator(".barlayer path:visible").first.wait_for()
        charts.last.locator(".pielayer path:visible").first.wait_for()
        self.settle()

    def settle(self) -> None:
        """Let Streamlit finish the WebSocket rerun and paint its canvas tables."""
        self.page.wait_for_timeout(350)
        self.page.locator('[data-stale="true"]:visible, [data-testid="stSpinner"]:visible').first.wait_for(
            state="hidden"
        )
        self.page.evaluate("document.fonts.ready")

    def click(self, target: Locator) -> None:
        target.click()

    def scroll(self, top: float) -> None:
        self.main.evaluate("(el, top) => el.scrollTop = top", top)

    def frame(self, target: Locator, y: int = 90) -> None:
        """Align a heading below the toolbar inside Streamlit's scroll container."""
        target.wait_for()
        top = self.main.evaluate("el => el.scrollTop")
        self.scroll(top + target.bounding_box()["y"] - y)

    def heading(self, title: str) -> Locator:
        return self.main.get_by_role("heading").filter(has_text=title)

    def navigate(self, title: str) -> None:
        self.click(self.sidebar.get_by_text(title, exact=True))
        self.heading(title).wait_for()
        self.settle()
        self.scroll(0)

    def filter_pipeline(self) -> None:
        self.navigate("Pipeline")
        self.click(self.main.get_by_role("combobox", name="Industry", exact=True))
        self.click(self.page.get_by_role("option").filter(has_text="Fabrication"))
        self.main.get_by_text("5 of 40 targets", exact=True).wait_for()
        self.settle()

    def open_target(self) -> None:
        select = self.main.get_by_role("combobox", name="Select a target")
        self.frame(select, 420)
        self.click(select)
        self.click(self.page.get_by_role("option").filter(has_text=TARGET))
        self.heading(TARGET).wait_for()
        self.settle()
        self.frame(self.heading(TARGET))

    def tab(self, title: str) -> None:
        tab = self.main.get_by_role("tab", name=title, exact=True)
        if tab.get_attribute("aria-selected") != "true":
            self.click(tab)
        expect(tab).to_have_attribute("aria-selected", "true")
        self.settle()


def capture(page: Page, url: str) -> None:
    """Capture the sample without writing any notes or changing any stages."""
    IMAGES.mkdir(parents=True, exist_ok=True)
    page.goto(url, wait_until="domcontentloaded")
    app = SampleApp(page)

    def save(name: str) -> None:
        page.mouse.move(0, 0)
        app.settle()
        path = IMAGES / f"{name}.png"
        page.screenshot(path=path, animations="disabled")
        print(path, flush=True)

    save("dashboard")
    app.frame(app.heading("Overdue actions"))
    save("follow-ups")
    app.filter_pipeline()
    app.open_target()
    app.tab("Stage history")
    app.frame(app.heading(TARGET), 165)
    save("detail")
    app.navigate("Weekly report")
    app.heading("Stage changes").wait_for()
    save("weekly-report")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?", help="Running Streamlit sample URL")
    parser.add_argument("--url", dest="app_url", help="Alternative to the positional URL")
    args = parser.parse_args()
    with sync_playwright() as api:
        browser = api.chromium.launch()
        try:
            page = browser.new_page(viewport=SIZE, device_scale_factor=1)
            capture(page, args.app_url or args.url or "http://localhost:8501")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
