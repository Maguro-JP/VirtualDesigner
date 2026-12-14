"""End-to-end browser regression for persisted VirtualDesigner space recovery.

Run with Python Playwright's Chromium installed, or set CHROMIUM_PATH to
a Chromium executable. Optional positional argument: HTML under test.
"""
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import TimeoutError, sync_playwright

KEY = "virtualdesigner.space.v1"
AVATAR = "virtualdesigner.avatar.v1"
ITEM = "virtualdesigner.item.v1"
FURNITURE = dict(item="lamp", x=25, y=60, scale=1.2, flip=True, main="#112233", accent="#445566")
LEGACY = dict(item="chair", x=50, y=50, scale=1, flip=False, main="#b07a45", accent="#7c4a21")
CASES = [
    ("fresh", None, "", [], False),
    ("valid", dict(name="Test room", items=[FURNITURE]), "Test room", [FURNITURE], False),
    ("legacy", dict(name="Old room", items=[dict(item="chair")]), "Old room", [LEGACY], False),
    ("bad JSON", "{", "", [], True),
    ("nonarray", dict(name="Kept", items={"item": "lamp"}), "Kept", [], True),
    ("null array", dict(name="Kept", items=[None]), "Kept", [], True),
    ("mixed", dict(name="Kept", items=[None, FURNITURE, dict(item="table", x=101)]), "Kept", [FURNITURE], True),
    ("overflow", dict(name="Kept", items=[FURNITURE] * 31), "Kept", [FURNITURE] * 30, True),
    ("bad room option", dict(name="Kept", lighting="missing", items=[FURNITURE]), "Kept", [FURNITURE], True),
]

def run_case(browser, html, raw, room, furniture, recovery):
    context = browser.new_context()
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("http://virtualdesigner.test/**", lambda route: route.fulfill(
        status=200, content_type="text/html; charset=utf-8", body=html))
    try:
        page.goto("http://virtualdesigner.test/")
        page.evaluate(
            """([roomKey, raw, avatarKey, itemKey]) => {
                if (raw === null) localStorage.removeItem(roomKey);
                else localStorage.setItem(roomKey, raw);
                localStorage.setItem(avatarKey, JSON.stringify({size: 1024}));
                localStorage.setItem(itemKey, JSON.stringify({size: 256}));
            }""", [KEY, raw if isinstance(raw, str) or raw is None else json.dumps(raw), AVATAR, ITEM])
        page.reload()
        assert not errors, errors
        for mode, expected_width in [("space", None), ("item", "256"), ("avatar", "1024"), ("space", None)]:
            page.locator(f'nav.tabs button[data-mode="{mode}"]').click(timeout=400)
            assert page.locator(f"#mode-{mode}").is_visible(), f"{mode} tab not switched"
            drawing = page.locator(f"#{mode}Preview svg")
            assert drawing.count() == 1, f"{mode} preview not rendered"
            if expected_width is not None:
                assert drawing.get_attribute("width") == expected_width
        assert ("復元しました" in page.locator("#spaceStatus").inner_text()) == recovery
        assert page.locator("#space-name").input_value() == room
        assert page.locator("#spaceItems .placement").count() == len(furniture)
        drawing = page.locator("#spacePreview svg").inner_html()
        assert "NaN" not in drawing, "invalid SVG geometry"
        page.locator('#space-name').fill("After edit")
        page.reload()
        assert not errors, errors
        page.locator('nav.tabs button[data-mode="space"]').click(timeout=400)
        assert page.locator("#space-name").input_value() == "After edit"
        saved = page.evaluate("key => JSON.parse(localStorage.getItem(key))", KEY)
        assert saved["items"] == furniture, saved["items"]
    finally:
        context.close()

def main():
    html = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("index.html")).read_text(encoding="utf-8")
    failures = 0
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"),
                                            args=["--no-sandbox"])
        for name, raw, room, furniture, recovery in CASES:
            try:
                run_case(browser, html, raw, room, furniture, recovery)
                print(f"PASS {name}")
            except (AssertionError, TimeoutError) as error:
                failures += 1
                print(f"FAIL {name}: {error}")
    print(f"{len(CASES) - failures}/{len(CASES)}")
    return int(bool(failures))

if __name__ == "__main__":
    raise SystemExit(main())
