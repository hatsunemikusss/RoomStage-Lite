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
from typing import Any, Dict

logger = logging.getLogger(__name__)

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


async def get_now_playing() -> Dict[str, Any]:
    """Query the active Windows media session (non-blocking, safe fallback if unavailable)."""
    try:
        sess = await asyncio.wait_for(_get_active_gsmtc_session(), timeout=1.2)
        if sess is None:
            return _idle_state()
        props = await asyncio.wait_for(sess.try_get_media_properties_async(), timeout=1.2)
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
    except Exception as exc:
        logger.debug("GSMTC query error: %s", exc)
        return _idle_state()


async def send_media_command(action: str) -> Dict[str, Any]:
    """Execute play_pause, next, or prev via Windows GSMTC with virtual media key fallback."""
    act = str(action or "").strip().lower()
    if act not in ("play_pause", "next", "prev"):
        return {"ok": False, "message": f"Unsupported media action: {act}"}

    handled = False
    try:
        sess = await asyncio.wait_for(_get_active_gsmtc_session(), timeout=1.2)
        if sess is not None:
            if act == "play_pause":
                handled = bool(await asyncio.wait_for(sess.try_toggle_play_pause_async(), timeout=1.2))
            elif act == "next":
                handled = bool(await asyncio.wait_for(sess.try_skip_next_async(), timeout=1.2))
            elif act == "prev":
                handled = bool(await asyncio.wait_for(sess.try_skip_previous_async(), timeout=1.2))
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
