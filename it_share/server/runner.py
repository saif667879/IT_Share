"""Background uvicorn runner so the Qt desktop UI stays 100% responsive."""

from __future__ import annotations

import asyncio
import logging
import socket
import threading
import time
import traceback

import uvicorn

from it_share.config import DEFAULT_PORT
from it_share.server.app import create_app
from it_share.server.network import find_free_port, get_local_lan_ip
from it_share.server.state import AppState

logger = logging.getLogger("it_share.server")


def _probe_tcp_listening(host: str, port: int, timeout: float = 0.25) -> bool:
    """Return True if a local TCP connection to the server port succeeds."""
    target = "127.0.0.1" if host in ("0.0.0.0", "", "::") else host
    try:
        with socket.create_connection((target, port), timeout=timeout):
            return True
    except OSError:
        return False


class ServerRunner:
    """Runs FastAPI + uvicorn on a background daemon thread."""

    def __init__(
        self,
        state: AppState,
        host: str = "0.0.0.0",
        port: int | None = None,
    ) -> None:
        self.state = state
        self.host = host
        self.port = port if port is not None else find_free_port(DEFAULT_PORT, host=host)
        self.lan_ip = get_local_lan_ip()
        self._app = create_app(state)
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._started_event = threading.Event()
        self._error: Exception | None = None
        self._last_error_text: str | None = None
        self._listening: bool = False

    @property
    def url(self) -> str:
        return f"http://{self.lan_ip}:{self.port}"

    @property
    def is_running(self) -> bool:
        return bool(
            self._listening
            and self._thread is not None
            and self._thread.is_alive()
            and self._error is None
        )

    @property
    def last_error(self) -> str | None:
        return self._last_error_text

    def verify_listening(self, timeout: float = 0.5) -> bool:
        """Actively verify that the local HTTP server socket is accepting connections."""
        if not self._thread or not self._thread.is_alive():
            self._listening = False
            return False
        ok = _probe_tcp_listening(self.host, self.port, timeout=timeout)
        self._listening = ok
        return ok

    def refresh_lan_ip(self) -> str:
        self.lan_ip = get_local_lan_ip()
        return self.lan_ip

    def start(self, timeout: float = 6.0, raise_on_error: bool = True) -> str:
        if self.is_running:
            return self.url

        self._started_event.clear()
        self._error = None
        self._last_error_text = None
        self._listening = False

        def _run() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self.state.bind_event_loop(loop)
            try:
                config = uvicorn.Config(
                    app=self._app,
                    host=self.host,
                    port=self.port,
                    log_config=None,
                    access_log=False,
                    lifespan="on",
                    ws="auto",
                    timeout_keep_alive=60,
                )
                server = uvicorn.Server(config)
                # Disable signal handler registration in non-main thread
                server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
                self._server = server

                async def _serve() -> None:
                    async def _wait_ready() -> None:
                        while not server.started:
                            if server.should_exit:
                                return
                            await asyncio.sleep(0.02)
                        self._started_event.set()

                    asyncio.create_task(_wait_ready())
                    await server.serve()

                loop.run_until_complete(_serve())
            except Exception as exc:
                self._error = exc
                self._last_error_text = f"{type(exc).__name__}: {exc}"
                logger.error("IT Share server crashed:\n%s", traceback.format_exc())
                self._started_event.set()
            finally:
                self._listening = False
                try:
                    loop.close()
                except Exception:
                    pass

        self._thread = threading.Thread(target=_run, name="ITShareServer", daemon=True)
        self._thread.start()

        signaled = self._started_event.wait(timeout=timeout)
        if self._error is not None:
            if raise_on_error:
                raise RuntimeError(f"Failed to start IT Share server: {self._error}") from self._error
            return self.url

        # Confirm the socket is genuinely accepting TCP connections
        deadline = time.monotonic() + min(2.0, timeout)
        while time.monotonic() < deadline:
            if self._error is not None:
                break
            if _probe_tcp_listening(self.host, self.port, timeout=0.25):
                self._listening = True
                return self.url
            time.sleep(0.05)

        if self._error is not None:
            if raise_on_error:
                raise RuntimeError(f"Failed to start IT Share server: {self._error}") from self._error
            return self.url

        if not signaled or not self._listening:
            self._last_error_text = (
                f"تعذر تشغيل الخادم المحلي على المنفذ {self.port} (لم يستجب الاتصال المحلي)."
            )
            if raise_on_error:
                raise RuntimeError(self._last_error_text)

        return self.url

    def stop(self, timeout: float = 3.0) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._server = None
        self._thread = None
        self._listening = False
