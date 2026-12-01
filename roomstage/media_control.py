"""Windows Global System Media Transport Controls (GSMTC) & media-key fallback.

Reads the currently playing track metadata (title, artist, album, source app, playback status)
from Windows 10/11 GSMTC and executes play/pause, next track, and previous track commands
with automatic fallback to virtual media keys for legacy players.
"""

from __future__ import annotations

import asyncio
import ctypes
import logging
import sys
import threading
from typing import Any, Coroutine, Dict, Optional

logger = logging.getLogger(__name__)

# Single-flight guard so stalled Windows GSMTC players can never pile up background threads
_gsmtc_lock = threading.Lock()


async def _run_winrt_with_hard_timeout(coro_factory, timeout_s: float = 0.8) -> Any:
    """Run a WinRT async call in a daemon thread with a HARD non-blocking timeout.

    WinRT IAsyncOperation futures are not always cancellable by asyncio.wait_for(),
    so running them on a daemon thread guarantees a hung media player can NEVER stall
    the main RoomStage Lite asyncio event loop or WebSocket handshakes.
    """
    if not _gsmtc_lock.acquire(blocking=False):
        return None
    loop = asyncio.get_running_loop()
    fut: asyncio.Future = loop.create_future()

    def _worker() -> None:
        try:
            res = asyncio.run(coro_factory())
            if not fut.done():
                loop.call_soon_threadsafe(fut.set_result, res)
        except Exception as exc:
            if not fut.done():
                loop.call_soon_threadsafe(fut.set_exception, exc)
        finally:
            _gsmtc_lock.release()

    threading.Thread(target=_worker, name="RoomStage-GSMTC", daemon=True).start()
    try:
        return await asyncio.wait_for(asyncio.shield(fut), timeout=timeout_s)
    except asyncio.TimeoutError:
        return None

# Virtual key codes for Windows hardware media keys (fallback when no GSMTC session exists)
_VK_MEDIA_NEXT_TRACK = 0xB0
_VK_MEDIA_PREV_TRACK = 0xB1
_VK_MEDIA_PLAY_PAUSE = 0xB3
_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002

_APP_NAME_MAP = {
    "chrome": "Chrome",
    "msedge": "Edge",
    "firefox": "Firefox",
    "spotify": "Spotify",
    "cloudmusic": "网易云音乐",
    "qqmusic": "QQ音乐",
    "kugou": "酷狗音乐",
    "kuwo": "酷我音乐",
    "applemusic": "Apple Music",
    "itunes": "iTunes",
    "potplayer": "PotPlayer",
    "vlc": "VLC",
    "foobar2000": "foobar2000",
    "musicbee": "MusicBee",
    "lx-music": "落雪音乐",
    "yesplaymusic": "YesPlayMusic",
}

_STATUS_MAP = {
    0: "closed",
    1: "opened",
    2: "changing",
    3: "stopped",
    4: "playing",
    5: "paused",
}


def _friendly_app_name(aumid: str) -> str:
    raw = (aumid or "").strip()
    if not raw:
        return ""
    low = raw.lower()
    for key, label in _APP_NAME_MAP.items():
        if key in low:
            return label
    # Trim exe suffix or Windows Store package family suffix
    short = raw.split("!")[-1].split("\\")[-1]
    if short.lower().endswith(".exe"):
        short = short[:-4]
    return short[:24]


def _send_virtual_media_key(vk_code: int) -> bool:
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        user32.keybd_event(vk_code, 0, _KEYEVENTF_EXTENDEDKEY, 0)
        user32.keybd_event(vk_code, 0, _KEYEVENTF_EXTENDEDKEY | _KEYEVENTF_KEYUP, 0)
        return True
    except Exception as exc:
        logger.debug("Virtual media key send failed: %s", exc)
        return False


def _idle_state() -> Dict[str, Any]:
    return {
        "available": False,
        "title": "",
        "artist": "",
        "album": "",
        "app": "",
        "status": "idle",
    }


async def _get_active_gsmtc_session():
    if sys.platform != "win32":
        return None
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as GSMTC,
        )
    except Exception:
        return None

    mgr = await GSMTC.request_async()
    sess = mgr.get_current_session()
    if sess is not None:
        return sess
    sessions = mgr.get_sessions()
    if sessions and len(sessions) > 0:
        return sessions[0]
    return None


async def _query_gsmtc_now_playing_impl() -> Dict[str, Any]:
    sess = await _get_active_gsmtc_session()
    if sess is None:
        return _idle_state()
    props = await sess.try_get_media_properties_async()
    pb = sess.get_playback_info()
    status_val = int(pb.playback_status) if pb is not None else 0
    status_str = _STATUS_MAP.get(status_val, "idle")
    title = (getattr(props, "title", "") or "").strip() if props else ""
    artist = (getattr(props, "artist", "") or "").strip() if props else ""
    album = (getattr(props, "album_title", "") or "").strip() if props else ""
    app = _friendly_app_name(getattr(sess, "source_app_user_model_id", "") or "")
    return {
        "available": bool(title or artist or app),
        "title": title,
        "artist": artist,
        "album": album,
        "app": app,
        "status": status_str,
    }


async def get_now_playing() -> Dict[str, Any]:
    """Query the active Windows media session with a hard non-blocking timeout."""
    if sys.platform != "win32":
        return _idle_state()
    try:
        res = await _run_winrt_with_hard_timeout(_query_gsmtc_now_playing_impl, timeout_s=0.8)
        return res if isinstance(res, dict) else _idle_state()
    except Exception as exc:
        logger.debug("GSMTC query error: %s", exc)
        return _idle_state()


async def _send_gsmtc_cmd_impl(act: str) -> bool:
    sess = await _get_active_gsmtc_session()
    if sess is None:
        return False
    if act == "play_pause":
        return bool(await sess.try_toggle_play_pause_async())
    if act == "next":
        return bool(await sess.try_skip_next_async())
    if act == "prev":
        return bool(await sess.try_skip_previous_async())
    return False


async def send_media_command(action: str) -> Dict[str, Any]:
    """Execute play_pause, next, or prev via Windows GSMTC with virtual media key fallback."""
    act = str(action or "").strip().lower()
    if act not in ("play_pause", "next", "prev"):
        return {"ok": False, "message": f"Unsupported media action: {act}"}

    handled = False
    try:
        res = await _run_winrt_with_hard_timeout(lambda: _send_gsmtc_cmd_impl(act), timeout_s=0.8)
        handled = bool(res)
    except Exception as exc:
        logger.debug("GSMTC command '%s' failed, falling back to media key: %s", act, exc)

    if not handled:
        vk_map = {
            "play_pause": _VK_MEDIA_PLAY_PAUSE,
            "next": _VK_MEDIA_NEXT_TRACK,
            "prev": _VK_MEDIA_PREV_TRACK,
        }
        handled = _send_virtual_media_key(vk_map[act])

    # Brief wait so player updates playback state before we query metadata
    await asyncio.sleep(0.15)
    media_state = await get_now_playing()
    return {"ok": handled, "action": act, "media": media_state}
