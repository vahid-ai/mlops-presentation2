#!/usr/bin/env python3
"""
Export a Reveal.js deck (backed by presentation.md) to PDF.

Usage:
  python export_presentation_pdf.py
  python export_presentation_pdf.py --output slides.pdf
  python export_presentation_pdf.py --index index.html --port 8765

Requirements:
  pip install playwright
  playwright install chromium
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import http.server
import socketserver
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export presentation.md (via Reveal index.html) to PDF."
    )
    parser.add_argument(
        "--index",
        default="index.html",
        help="Reveal entry HTML file (default: index.html).",
    )
    parser.add_argument(
        "--output",
        default="presentation.pdf",
        help="Output PDF path (default: presentation.pdf).",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host for temporary local server (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port for temporary local server (default: 8000).",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=60,
        help="Max seconds to wait for deck render before printing (default: 60).",
    )
    return parser.parse_args()


@contextlib.contextmanager
def local_http_server(root: Path, host: str, port: int):
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(root)
    )
    # Threading server keeps page assets responsive while printing.
    server = socketserver.ThreadingTCPServer((host, port), handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def wait_for_reveal_ready(page, timeout_seconds: int) -> None:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        ready = page.evaluate(
            """
            () => {
              const revealReady = !!window.Reveal && Reveal.isReady && Reveal.isReady();
              const hasSlides = document.querySelectorAll('.reveal .slides section').length > 0;
              const pendingMermaid = document.querySelectorAll('.mermaid[data-processed="false"]').length;
              return revealReady && hasSlides && pendingMermaid === 0;
            }
            """
        )
        if ready:
            return
        page.wait_for_timeout(300)
    raise TimeoutError("Timed out waiting for Reveal/Mermaid render to complete.")


def export_pdf(index_path: Path, output_path: Path, host: str, port: int, timeout: int) -> None:
    root = index_path.parent.resolve()
    index_name = index_path.name
    with local_http_server(root, host, port):
        url = f"http://{host}:{port}/{index_name}?print-pdf"
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto(url, wait_until="networkidle", timeout=timeout * 1000)
            wait_for_reveal_ready(page, timeout)
            page.pdf(
                path=str(output_path),
                format="A4",
                landscape=True,
                print_background=True,
                margin={"top": "0.2in", "right": "0.2in", "bottom": "0.2in", "left": "0.2in"},
            )
            browser.close()


def main() -> None:
    args = parse_args()
    index_path = Path(args.index).resolve()
    if not index_path.exists():
        raise FileNotFoundError(f"Index file not found: {index_path}")

    output_path = Path(args.output).resolve()
    export_pdf(
        index_path=index_path,
        output_path=output_path,
        host=args.host,
        port=args.port,
        timeout=args.timeout_seconds,
    )
    print(f"PDF exported to: {output_path}")


if __name__ == "__main__":
    main()
