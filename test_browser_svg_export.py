"""End-to-end SVG save checks. Install Playwright Chromium before running."""
import os
from pathlib import Path
import threading
import unittest
from xml.etree import ElementTree

import server

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright not installed")
class BrowserSvgExport(unittest.TestCase):
    def test_svg_save(self):
        httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        worker = threading.Thread(target=httpd.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(httpd.shutdown)
        base = f"http://127.0.0.1:{httpd.server_port}"
        svg = '<svg xmlns="http://www.w3.org/2000/svg"><title>道具</title></svg>'
        cases = {
            "live": (None, None, None, "SVG をサーバーから保存しました。"),
            "valid": (200, "image/svg+xml; charset=utf-8", svg, "SVG をサーバーから保存しました。"),
            "html": (200, "text/html", "<html><body>maintenance</body></html>", "保存しませんでした。"),
            "wrong-root": (200, "image/svg+xml", "<image/>", "保存しませんでした。"),
            "truncated": (200, "image/svg+xml", '<svg xmlns="http://www.w3.org/2000/svg"><g>', "保存しませんでした。"),
            "http400": (400, "application/json", '{"error":"invalid fixture"}', "invalid fixture"),
            "offline": (0, None, None, "ブラウザ内で作った SVG を保存しました。"),
        }
        with sync_playwright() as p:
            exe = os.environ.get("CHROME_EXECUTABLE")
            browser = p.chromium.launch(executable_path=exe)
            for mode in ("avatar", "space", "item"):
                for name, (code, mime, body, status) in cases.items():
                    with self.subTest(mode=mode, scenario=name):
                        page = browser.new_page(accept_downloads=True)
                        try:
                            page.goto(base)
                            page.locator(f"button[data-mode={mode}]").click()
                            if code is not None:
                                page.route("**/api/" + mode + "?format=svg", lambda route:
                                           route.abort() if code == 0 else route.fulfill(
                                               status=code, content_type=mime, body=body))
                            events = []
                            page.on("download", lambda download: events.append(download))
                            button = page.locator(f"#{mode}Form").get_by_role("button", name="SVG保存", exact=True)
                            saves = name in ("live", "valid", "offline")
                            if saves:
                                with page.expect_download(timeout=4000) as result:
                                    button.click()
                                dl = result.value
                                self.assertEqual(dl.suggested_filename, mode + ".svg")
                                raw = Path(dl.path()).read_bytes()
                                self.assertEqual(ElementTree.fromstring(raw).tag, "{http://www.w3.org/2000/svg}svg")
                                if name == "valid":
                                    self.assertEqual(raw, svg.encode("utf-8"))
                            else:
                                button.click()
                            state = page.locator(f"#{mode}Status")
                            page.wait_for_function("(args) => document.getElementById(args[0]).textContent !== args[1]",
                                                   arg=[mode + "Status", ""], timeout=4000)
                            self.assertIn(status, state.inner_text())
                            if not saves:
                                self.assertEqual(events, [])
                        finally:
                            page.close()
            browser.close()


if __name__ == "__main__":
    unittest.main()
