"""Optional Chrome integration with simulated camera; no physical camera access."""
import os
import time
from pathlib import Path
from threading import Thread
import pytest
from werkzeug.serving import make_server

playwright = pytest.importorskip('playwright.sync_api')


def wait_js(page, expression):
    # Poll through CDP without Playwright's string-eval helper (CSP forbids eval).
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if page.evaluate('() => (' + expression + ')'):
            return
        page.wait_for_timeout(50)
    raise AssertionError(expression)


@pytest.fixture
def browser_page(app, authorized):
    executable = os.getenv('TEST_CHROME_PATH', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    if not Path(executable).exists():
        pytest.skip('Set TEST_CHROME_PATH to a local Chromium browser')
    server = make_server('127.0.0.1', 0, app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True); thread.start()
    origin = f'http://127.0.0.1:{server.server_port}'
    try:
        with playwright.sync_playwright() as driver:
            browser = driver.chromium.launch(executable_path=executable, headless=True,
                args=[])
            context = browser.new_context(viewport={'width':390, 'height':844}, is_mobile=True,
                has_touch=True)
            context.add_cookies([{'name':'session', 'value':authorized.get_cookie('session').value, 'url':origin}])
            page = context.new_page()
            yield page, origin
            browser.close()
    finally:
        server.shutdown();thread.join(timeout=5)


