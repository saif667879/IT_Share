"""IT Share application entry point.

Launches the embedded FastAPI + WebSocket LAN server and the PySide6 Arabic RTL
Windows desktop interface. Supports `--headless` for CLI/testing verification.
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import tempfile
import time
from pathlib import Path


def get_log_file_path() -> Path:
    return Path(tempfile.gettempdir()) / "IT_Share.log"


def configure_windowed_stdio() -> None:
    """Protect against sys.stdout/sys.stderr being None in PyInstaller windowed mode."""
    log_path = get_log_file_path()
    stream = None
    if sys.stdout is None or sys.stderr is None:
        try:
            stream = open(log_path, "a", encoding="utf-8", buffering=1)
        except OSError:
            stream = open(os.devnull, "w", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream

    # Always attach a safe file handler for diagnostics without touching console streams
    root_logger = logging.getLogger("it_share")
    if not root_logger.handlers:
        root_logger.setLevel(logging.INFO)
        try:
            fh = logging.FileHandler(log_path, encoding="utf-8")
            fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
            root_logger.addHandler(fh)
        except OSError:
            root_logger.addHandler(logging.NullHandler())


configure_windowed_stdio()

from it_share.config import APP_NAME, DEFAULT_PORT  # noqa: E402
from it_share.server.runner import ServerRunner  # noqa: E402
from it_share.server.state import AppState  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} — Lossless Local Wi-Fi File Transfer")
    parser.add_argument("--port", type=int, default=None, help=f"Server port (default: auto starting at {DEFAULT_PORT})")
    parser.add_argument("--download-dir", type=Path, default=None, help="Destination directory for received files")
    parser.add_argument("--headless", action="store_true", help="Run transfer server without GUI")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    configure_windowed_stdio()
    args = parse_args(argv)
    state = AppState(download_dir=args.download_dir)
    runner = ServerRunner(state=state, port=args.port)

    if args.headless:
        url = runner.start(raise_on_error=True)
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

    # Start server without aborting GUI startup so any error is shown in a clear red UI banner
    runner.start(raise_on_error=False)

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
