"""IT Share application entry point.

Launches the embedded FastAPI + WebSocket LAN server and the PySide6 Arabic RTL
Windows desktop interface. Supports `--headless` for CLI/testing verification.
"""

from __future__ import annotations

import argparse
import signal
import sys
import time
from pathlib import Path

from it_share.config import APP_NAME, DEFAULT_PORT
from it_share.server.runner import ServerRunner
from it_share.server.state import AppState


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} — Lossless Local Wi-Fi File Transfer")
    parser.add_argument("--port", type=int, default=None, help=f"Server port (default: auto starting at {DEFAULT_PORT})")
    parser.add_argument("--download-dir", type=Path, default=None, help="Destination directory for received files")
    parser.add_argument("--headless", action="store_true", help="Run transfer server without GUI")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    state = AppState(download_dir=args.download_dir)
    runner = ServerRunner(state=state, port=args.port)
    url = runner.start()

    if args.headless:
        print(f"{APP_NAME} headless server running at {url}")
        print(f"Download directory: {state.download_dir}")
        stop_requested = False

        def _handle_sig(_signum, _frame):
            nonlocal stop_requested
            stop_requested = True

        signal.signal(signal.SIGINT, _handle_sig)
        signal.signal(signal.SIGTERM, _handle_sig)
        try:
            while not stop_requested:
                time.sleep(0.25)
        finally:
            runner.stop()
        return 0

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from it_share.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

    window = MainWindow(state=state, runner=runner)
    window.show()
    exit_code = app.exec()
    runner.stop()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
