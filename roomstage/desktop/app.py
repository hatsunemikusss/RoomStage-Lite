"""Runs dual HTTP/HTTPS RoomStage Lite servers alongside a native PyWebView window & system tray."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import webbrowser
from typing import Optional

import uvicorn
from PIL import Image, ImageDraw

from roomstage.engine import RoomStageEngine
from roomstage.logging_utils import setup_logging
from roomstage.network.server import create_app

logger = logging.getLogger(__name__)


def _create_tray_icon_image() -> Image.Image:
    # Swiss geometric mark: warm paper square, carbon black ring, vermilion signal dot
    img = Image.new("RGBA", (64, 64), (245, 244, 240, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, 63, 63), outline=(17, 17, 17, 255), width=3)
    draw.ellipse((10, 10, 54, 54), outline=(17, 17, 17, 255), width=4)
    draw.ellipse((23, 23, 41, 41), fill=(225, 38, 28, 255))
    return img


class DualServerHost:
    """Hosts FastAPI simultaneously on HTTP (8080, dashboard + fallback) and HTTPS (8443, phone AudioWorklet + mic)."""

    def __init__(self, engine: RoomStageEngine):
        self.engine = engine
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._http_server: Optional[uvicorn.Server] = None
        self._https_server: Optional[uvicorn.Server] = None
        self._ready_event = threading.Event()
        self._error: Optional[str] = None

    @property
    def dashboard_url(self) -> str:
        return f"http://127.0.0.1:{self.engine.config.http_port}/dashboard"

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run_loop, name="RoomStage-Server", daemon=True)
        self._thread.start()
        self._ready_event.wait(timeout=8.0)
        if self._error:
            raise RuntimeError(self._error)

    def stop(self) -> None:
        if self._http_server:
            self._http_server.should_exit = True
        if self._https_server:
            self._https_server.should_exit = True
        if self._loop and self._loop.is_running():
            fut = asyncio.run_coroutine_threadsafe(self.engine.shutdown(), self._loop)
            try:
                fut.result(timeout=4.0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=4.0)

    def _run_loop(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._serve_all())
        except Exception as exc:
            self._error = str(exc)
            logger.exception("DualServerHost failed")
            self._ready_event.set()
        finally:
            try:
                self._loop.close()
            except Exception:
                pass

    async def _serve_all(self) -> None:
        _, srv_crt, srv_key = self.engine.prepare_certificates()
        await self.engine.startup()
        app = create_app(self.engine)

        http_cfg = uvicorn.Config(
            app,
            host="0.0.0.0",
            port=self.engine.config.http_port,
            log_level="warning",
            log_config=None,
            loop="asyncio",
        )
        https_cfg = uvicorn.Config(
            app,
            host="0.0.0.0",
            port=self.engine.config.https_port,
            ssl_certfile=str(srv_crt),
            ssl_keyfile=str(srv_key),
            log_level="warning",
            log_config=None,
            loop="asyncio",
        )
        self._http_server = uvicorn.Server(http_cfg)
        self._https_server = uvicorn.Server(https_cfg)
        # Prevent uvicorn from hijacking OS signals on background thread
        self._http_server.install_signal_handlers = lambda: None
        self._https_server.install_signal_handlers = lambda: None

        tasks = [
            asyncio.create_task(self._http_server.serve()),
            asyncio.create_task(self._https_server.serve()),
        ]
        await asyncio.sleep(0.35)
        self._ready_event.set()
        await asyncio.gather(*tasks, return_exceptions=True)


def run_desktop_app(browser_only: bool = False) -> None:
    setup_logging(logging.INFO, overwrite=True)
    logger.info("Starting RoomStage Lite desktop host (browser_only=%s)", browser_only)
    engine = RoomStageEngine()
    host = DualServerHost(engine)
    host.start()

    if browser_only:
        print(f"RoomStage Lite 控制台地址: {host.dashboard_url}")
        print(f"手机 HTTPS 扫码地址: {engine.get_join_links()['https_url']}")
        webbrowser.open(host.dashboard_url)
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            host.stop()
        return

    import pystray
    import webview

    window = webview.create_window(
        "RoomStage Lite · 全屋声场青春版",
        host.dashboard_url,
        width=1240,
        height=800,
        min_size=(960, 640),
        background_color="#f5f4f0",
    )

    def _open_save_log_dialog(default_filename: str) -> Optional[str]:
        from pathlib import Path

        desktop_dir = Path.home() / "Desktop"
        init_dir = str(desktop_dir if desktop_dir.exists() else Path.home())
        file_types = (
            "RoomStage Lite 完整诊断日志 (*.log)",
            "RoomStage Lite 日志压缩包 (*.zip)",
            "JSON 状态与日志 (*.json)",
            "所有文件 (*.*)",
        )
        dialog_type = getattr(getattr(webview, "FileDialog", None), "SAVE", webview.SAVE_DIALOG)
        res = window.create_file_dialog(
            dialog_type,
            directory=init_dir,
            save_filename=default_filename,
            file_types=file_types,
        )
        if not res:
            return None
        if isinstance(res, (list, tuple)):
            return str(res[0]) if res else None
        return str(res)

    engine.save_dialog_callback = _open_save_log_dialog

    quitting = {"flag": False}

    def on_closing():
        if quitting["flag"]:
            return True
        # Hide to tray instead of killing active broadcast
        window.hide()
        return False

    window.events.closing += on_closing

    def show_window(icon=None, item=None):
        window.show()
        try:
            window.restore()
        except Exception:
            pass

    def quit_app(icon, item=None):
        quitting["flag"] = True
        try:
            icon.stop()
        except Exception:
            pass
        try:
            window.destroy()
        except Exception:
            pass

    tray = pystray.Icon(
        "RoomStageLite",
        _create_tray_icon_image(),
        "RoomStage Lite · 全屋声场青春版",
        menu=pystray.Menu(
            pystray.MenuItem("打开控制台", show_window, default=True),
            pystray.MenuItem("停止并退出", quit_app),
        ),
    )
    tray_thread = threading.Thread(target=tray.run, name="RoomStage-Tray", daemon=True)
    tray_thread.start()

    try:
        webview.start(gui="edgechromium")
    finally:
        quitting["flag"] = True
        try:
            tray.stop()
        except Exception:
            pass
        host.stop()
