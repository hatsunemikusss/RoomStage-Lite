"""Runs dual HTTP/HTTPS RoomStage Lite servers alongside a native PyWebView window & system tray."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Optional

import uvicorn
from PIL import Image, ImageDraw

from roomstage.config import RoomStageConfig, get_app_data_dir
from roomstage.engine import RoomStageEngine
from roomstage.logging_utils import setup_logging
from roomstage.network.server import create_app

logger = logging.getLogger(__name__)

_DOTNET_REMOTE_SOURCES_CONFIG = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    "<configuration>\n"
    "  <runtime>\n"
    '    <loadFromRemoteSources enabled="true" />\n'
    "  </runtime>\n"
    "</configuration>\n"
)


def _prepare_windows_clr_runtime() -> None:
    """Prevent Windows Mark-of-the-Web (Zone.Identifier) from blocking bundled .NET / WebView2 DLLs."""
    if sys.platform != "win32":
        return

    # 1. Best-effort strip of Zone.Identifier NTFS ADS on bundled assemblies
    base_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    for sub in ("pythonnet", "clr_loader", "webview"):
        target = base_dir / sub
        if not target.exists():
            continue
        for dll in target.rglob("*.dll"):
            ads = f"{dll}:Zone.Identifier"
            try:
                if os.path.exists(ads):
                    os.remove(ads)
            except OSError:
                pass

    # 2. Pre-load pythonnet with <loadFromRemoteSources enabled="true"/> so even read-only
    #    extracted directories load Python.Runtime.dll and Microsoft.Web.WebView2.*.dll cleanly.
    cfg_path: Optional[Path] = None
    if getattr(sys, "frozen", False):
        exe_cfg = Path(sys.executable).with_name(f"{Path(sys.executable).name}.config")
        if exe_cfg.exists():
            cfg_path = exe_cfg
    if cfg_path is None:
        candidate = get_app_data_dir() / "clr_remote_sources.config"
        try:
            if not candidate.exists():
                candidate.write_text(_DOTNET_REMOTE_SOURCES_CONFIG, encoding="utf-8")
            cfg_path = candidate
        except OSError:
            cfg_path = None

    if cfg_path is not None:
        try:
            import clr_loader
            import pythonnet

            pythonnet.load(clr_loader.get_netfx(config_file=cfg_path))
        except Exception as exc:
            logger.debug("Pre-loading pythonnet with loadFromRemoteSources failed: %s", exc)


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


def _acquire_single_instance_mutex(http_port: int) -> tuple[bool, Optional[int]]:
    """Return (is_primary, mutex_handle). Prevents duplicate instances binding the same ports."""
    if sys.platform != "win32":
        return True, None
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        name = f"Local\\RoomStageLite_Instance_{int(http_port)}"
        handle = kernel32.CreateMutexW(None, False, name)
        last_err = ctypes.get_last_error()
        if not handle:
            return True, None
        if last_err == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return False, None
        return True, int(handle)
    except Exception:
        return True, None


def _activate_existing_instance(http_port: int, browser_only: bool = False) -> None:
    """Ask an already-running RoomStage Lite instance to bring its window to front."""
    import urllib.request

    dashboard_url = f"http://127.0.0.1:{int(http_port)}/dashboard"
    if not browser_only:
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{int(http_port)}/api/show-window", method="POST")
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                if resp.status == 200:
                    return
        except Exception:
            pass
    webbrowser.open(dashboard_url)


def run_desktop_app(browser_only: bool = False) -> None:
    cfg = RoomStageConfig.load()
    is_primary, mutex_handle = _acquire_single_instance_mutex(cfg.http_port)
    if not is_primary:
        _activate_existing_instance(cfg.http_port, browser_only=browser_only)
        return

    setup_logging(logging.INFO, overwrite=True)
    logger.info("Starting RoomStage Lite desktop host (browser_only=%s)", browser_only)
    engine = RoomStageEngine(config=cfg)
    host = DualServerHost(engine)
    host.start()

    if browser_only:
        engine.show_window_callback = lambda: webbrowser.open(host.dashboard_url)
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
            if mutex_handle and sys.platform == "win32":
                try:
                    import ctypes
                    ctypes.windll.kernel32.CloseHandle(mutex_handle)
                except Exception:
                    pass
        return

    import pystray

    def _run_browser_tray_fallback(reason: Exception) -> None:
        logger.warning(
            "Native PyWebView window unavailable (%s); falling back to system browser + tray icon.",
            reason,
        )
        webbrowser.open(host.dashboard_url)

        def open_browser(icon=None, item=None):
            webbrowser.open(host.dashboard_url)

        engine.show_window_callback = open_browser

        def quit_tray(icon, item=None):
            try:
                icon.stop()
            except Exception:
                pass

        tray_fb = pystray.Icon(
            "RoomStageLite",
            _create_tray_icon_image(),
            "RoomStage Lite · 全屋声场青春版",
            menu=pystray.Menu(
                pystray.MenuItem("在浏览器打开控制台", open_browser, default=True),
                pystray.MenuItem("停止并退出", quit_tray),
            ),
        )
        try:
            tray_fb.run()
        finally:
            host.stop()

    try:
        _prepare_windows_clr_runtime()
        import webview

        window = webview.create_window(
            "RoomStage Lite · 全屋声场青春版",
            host.dashboard_url,
            width=1240,
            height=800,
            min_size=(960, 640),
            background_color="#f5f4f0",
        )
    except Exception as exc:
        _run_browser_tray_fallback(exc)
        return

    def _open_save_log_dialog(default_filename: str) -> Optional[str]:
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

    engine.show_window_callback = show_window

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

    fallback_exc: Optional[Exception] = None
    try:
        webview.start(gui="edgechromium")
    except Exception as exc:
        fallback_exc = exc
    finally:
        quitting["flag"] = True
        try:
            tray.stop()
        except Exception:
            pass

    if fallback_exc is not None:
        engine.save_dialog_callback = None
        _run_browser_tray_fallback(fallback_exc)
    else:
        host.stop()

    if mutex_handle and sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(mutex_handle)
        except Exception:
            pass
