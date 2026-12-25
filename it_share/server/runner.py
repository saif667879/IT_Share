"""Background uvicorn runner so the Qt desktop UI stays 100% responsive."""

from __future__ import annotations

import asyncio
import threading
import time

import uvicorn

from it_share.config import DEFAULT_PORT
from it_share.server.app import create_app
from it_share.server.network import find_free_port, get_local_lan_ip
from it_share.server.state import AppState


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

    @property
    def url(self) -> str:
        return f"http://{self.lan_ip}:{self.port}"

    def refresh_lan_ip(self) -> str:
        self.lan_ip = get_local_lan_ip()
        return self.lan_ip

    def start(self, timeout: float = 5.0) -> str:
        if self._thread and self._thread.is_alive():
            return self.url

        self._started_event.clear()
        self._error = None

        def _run() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self.state.bind_event_loop(loop)
            config = uvicorn.Config(
                app=self._app,
                host=self.host,
                port=self.port,
                log_level="warning",
                access_log=False,
                ws="auto",
                timeout_keep_alive=60,
            )
            server = uvicorn.Server(config)
            # Disable signal handler registration in non-main thread
            server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
            self._server = server

            async def _serve() -> None:
                # Poll until server.started becomes True
                async def _wait_ready() -> None:
                    while not server.started:
                        if server.should_exit:
                            return
                        await asyncio.sleep(0.02)
                    self._started_event.set()

                asyncio.create_task(_wait_ready())
                await server.serve()

            try:
                loop.run_until_complete(_serve())
            except Exception as exc:
                self._error = exc
                self._started_event.set()
            finally:
                loop.close()

        self._thread = threading.Thread(target=_run, name="ITShareServer", daemon=True)
        self._thread.start()

        self._started_event.wait(timeout=timeout)
        if self._error is not None:
            raise RuntimeError(f"Failed to start IT Share server: {self._error}") from self._error
        return self.url

    def stop(self, timeout: float = 3.0) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._server = None
        self._thread = None
