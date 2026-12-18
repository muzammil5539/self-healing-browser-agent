import pytest


@pytest.fixture(scope="session")
def browser():
    """A headless Chromium, or skip browser tests where none is installed."""
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    try:
        b = pw.chromium.launch()
    except Exception as exc:  # no browser binary on this machine
        pw.stop()
        pytest.skip(f"Chromium not available: {exc}")
    yield b
    b.close()
    pw.stop()
