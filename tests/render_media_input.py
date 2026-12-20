# Copyright (c) 2026 Alex Mextner.
"""
Render actual Torrents custom elements in an isolated CI browser fixture.

No Home Assistant login or external requests are used. The fixture service replies
are synthetic. Before uses unchanged production search and torrent components;
after uses the new production input, with the same surrounding theme and data.
"""

# Standalone CI utility with assertions intentionally verifying real render output.
# ruff: noqa: INP001, T201, S101
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import logging
import os
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import Page

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[1]
OLD_CARD = ROOT / "www/community/rutracker-results-card/rutracker-results-card.js"
NEW_CARD = ROOT / "www/community/media-search-card/media-search-card.js"
FIXTURE = ROOT / "tests/browser-dom/media_input_fixture.js"
PLAYWRIGHT_VERSION = "1.65.2"
BASE_CLASSES = {
    "RuTrackerSearchCard": (
        "class TransmissionAddCard",
        "ea376fab1bee4123b66313b1c2a3ba25721931c7ec17380a21774fe6d8c75318",
    ),
    "TransmissionTorrentsCard": (
        "if (!customElements",
        "b58446c05347547aebf64481a6c63ecf5b959d2ac87f1370fd11c97f9a2dd75b",
    ),
}
HTML = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{font-family:Arial,sans-serif;--primary-color:#03a9f4;--primary-text-color:#212121;
--secondary-text-color:#60717c;--card-background-color:#fff;--secondary-background-color:#f2f5f7;
--divider-color:#d9e1e7;--text-primary-color:#fff;--success-color:#21864a}
*{box-sizing:border-box}body{margin:0;background:#eef2f5;color:#212121}
aside{padding:10px 16px;font-size:11px;color:#536676;background:#e3eaf0}
header{font-size:22px;font-weight:600;padding:18px 16px;max-width:900px;margin:auto}
main{display:grid;gap:14px;max-width:900px;padding:0 12px 24px;margin:auto;min-width:0}
</style></head><body>
<aside>Component fixture · synthetic service data · not live Home Assistant</aside>
<header>Torrents</header><main id="fixture"></main></body></html>"""


def sha(path: Path) -> str:
    """Hash source and image bytes for the receipt."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_baseline() -> dict[str, str]:
    """Require the before components to retain their original source bytes."""
    source = OLD_CARD.read_text()
    observed = {}
    for name, (ending, expected) in BASE_CLASSES.items():
        start = source.index("class " + name)
        end = source.index(ending, start)
        digest = hashlib.sha256(source[start:end].encode()).hexdigest()
        if digest != expected:
            message = f"Before component changed: {name}"
            raise ValueError(message)
        observed[name] = digest
    return observed


def measure(page: Page, mode: str) -> dict:
    """Record actual DOM bounds instead of inferring mobile fit from CSS."""
    return page.evaluate(
        """mode => {
const root=document.querySelector(mode==="before"?"rutracker-search-card":"media-search-card");
const query=root.shadowRoot.getElementById("query");
const bounds=query.getBoundingClientRect();
const torrent=document.querySelector("transmission-torrents-card").getBoundingClientRect();
return {
  viewport_width:innerWidth,scroll_width:document.documentElement.scrollWidth,
  input:{x:bounds.x,y:bounds.y,width:bounds.width,height:bounds.height},
  torrent_y:torrent.y,
  input_count:document.querySelectorAll("media-search-card,rutracker-search-card").length,
  service_calls:window.fixtureCalls.map(row=>row.service)
};
}""",
        mode,
    )


def capture(page: Page, output: Path, name: str, mode: str) -> dict:
    """Capture a real browser rendering and verify its meaningful placement."""
    metrics = measure(page, mode)
    if mode != "before":
        assert metrics["input"]["y"] < metrics["torrent_y"], metrics
        assert metrics["input"]["x"] >= 0, metrics
        assert (
            metrics["input"]["x"] + metrics["input"]["width"]
            <= metrics["viewport_width"]
        ), metrics
        assert metrics["input"]["height"] >= 42, metrics
        assert metrics["scroll_width"] <= metrics["viewport_width"], metrics
        assert metrics["input_count"] == 1, metrics
    path = output / f"{name}.png"
    page.screenshot(path=str(path), full_page=True, animations="disabled")
    LOGGER.info("Captured %s", path.name)
    return {"path": path.name, "sha256": sha(path), "metrics": metrics}


def render(output: Path) -> dict:
    """Use the pinned Python package and its bundled driver only in CI."""
    from playwright.sync_api import sync_playwright  # noqa: PLC0415

    version = importlib.metadata.version("playwright")
    if version != PLAYWRIGHT_VERSION:
        message = f"Expected Playwright {PLAYWRIGHT_VERSION}, got {version}"
        raise ValueError(message)
    baseline = validate_baseline()
    captures = []
    with sync_playwright() as engine:
        browser = engine.chromium.launch(headless=True)
        browser_version = browser.version
        try:
            for width in (320, 390, 1280):
                page = browser.new_page(
                    viewport={"width": width, "height": 900}, locale="ru-RU"
                )
                page.set_default_timeout(10000)
                page.route("**/*", lambda route: route.abort())
                page.set_content(HTML)
                page.add_script_tag(path=str(OLD_CARD))
                page.add_script_tag(path=str(NEW_CARD))
                page.add_script_tag(path=str(FIXTURE))
                page.evaluate("window.mountMediaFixture('before')")
                before = capture(page, output, f"before-{width}", "before")
                page.evaluate("window.mountMediaFixture('after')")
                after = capture(page, output, f"after-{width}", "after")
                assert before["sha256"] != after["sha256"], "Identical before/after"
                assert after["metrics"]["input"]["y"] < before["metrics"]["input"]["y"]
                captures.extend((before, after))
                card = page.locator("media-search-card")
                card.locator("#query").fill("https://www.youtube.com/watch?v=fixture")
                card.locator("#query").press("Enter")
                card.get_by_role("button", name="Скачать", exact=True).wait_for()
                assert card.get_by_role(
                    "button", name="Скачать", exact=True
                ).is_enabled()
                captures.append(
                    capture(page, output, f"video-preview-{width}", "after")
                )
                card.get_by_role("button", name="Другие варианты", exact=True).click()
                card.locator("#format").select_option("uhd")
                card.locator("#saveAs").select_option("movies")
                captures.append(
                    capture(page, output, f"other-variant-{width}", "after")
                )
                calls = page.evaluate("window.fixtureCalls.map(row=>row.service)")
                assert not {"download_video", "add_prepared_torrent"}.intersection(
                    calls
                )
                page.close()
        finally:
            browser.close()
    return {
        "status": "passed",
        "scope": "isolated production components; synthetic service data; not live HA",
        "playwright": version,
        "chromium": browser_version,
        "before_component_sha256": baseline,
        "sources": {
            str(path.relative_to(ROOT)): sha(path)
            for path in (OLD_CARD, NEW_CARD, FIXTURE)
        },
        "screenshots": captures,
    }


def main() -> int:
    """Write private automatic logs and a durable machine-readable result."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    descriptor, temporary = tempfile.mkstemp(prefix="ha-media-visual-", suffix=".log")
    Path(temporary).chmod(0o600)
    os.close(descriptor)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(temporary)],
    )
    LOGGER.info("Automatic log: %s", temporary)
    receipt = {"started_at": datetime.now(UTC).isoformat()}
    result = 0
    try:
        receipt.update(render(output))
    except Exception as error:  # Preserve failed CI evidence with traceback.
        LOGGER.exception("Component rendering failed")
        receipt.update(status="failed", error=f"{type(error).__name__}: {error}")
        result = 1
    receipt["finished_at"] = datetime.now(UTC).isoformat()
    receipt["returncode"] = result
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    LOGGER.info(
        "Result: %s; receipt: %s; automatic log: %s",
        result,
        output / "receipt.json",
        temporary,
    )
    logging.shutdown()
    shutil.copy2(temporary, output / "execution.log")
    Path(temporary).unlink()
    print(json.dumps({"output": str(output), "returncode": result}))
    return result


if __name__ == "__main__":
    raise SystemExit(main())
