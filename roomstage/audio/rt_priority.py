"""Windows real-time audio scheduling & power-throttling protection helpers.

Prevents Windows 11 EcoQoS / background timer coalescing from starving WASAPI
capture/render callbacks when the desktop window is minimized or on battery,
and registers audio threads with MMCSS ("Pro Audio") for glitch-free playback.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from typing import Optional

logger = logging.getLogger(__name__)

_PROCESS_POWER_THROTTLING = 4
_PROCESS_POWER_THROTTLING_CURRENT_VERSION = 1
_PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 0x1
_PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION = 0x4
_ABOVE_NORMAL_PRIORITY_CLASS = 0x00008000


class _ProcessPowerThrottlingState(ctypes.Structure):
    _fields_ = [
        ("Version", ctypes.c_uint32),
        ("ControlMask", ctypes.c_uint32),
        ("StateMask", ctypes.c_uint32),
    ]


def enable_realtime_process_mode() -> bool:
    """Request 1ms timer resolution and disable Windows 11 EcoQoS / timer throttling."""
    if sys.platform != "win32":
        return False
    timer_active = False
    try:
        ctypes.windll.winmm.timeBeginPeriod(1)
        timer_active = True
    except Exception:
        pass

    try:
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.SetProcessInformation.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_uint32,
        ]
        k32.SetProcessInformation.restype = ctypes.c_int
        k32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k32.SetPriorityClass.restype = ctypes.c_int

        hproc = k32.GetCurrentProcess()
        # Disable both EcoQoS CPU throttling and Windows 11 timer-resolution ignoring
        full_mask = _PROCESS_POWER_THROTTLING_EXECUTION_SPEED | _PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION
        state = _ProcessPowerThrottlingState(_PROCESS_POWER_THROTTLING_CURRENT_VERSION, full_mask, 0)
        ok = k32.SetProcessInformation(hproc, _PROCESS_POWER_THROTTLING, ctypes.byref(state), ctypes.sizeof(state))
        if not ok:
            # Windows 10 fallback: only EXECUTION_SPEED flag is supported
            state_w10 = _ProcessPowerThrottlingState(
                _PROCESS_POWER_THROTTLING_CURRENT_VERSION,
                _PROCESS_POWER_THROTTLING_EXECUTION_SPEED,
                0,
            )
            k32.SetProcessInformation(
                hproc, _PROCESS_POWER_THROTTLING, ctypes.byref(state_w10), ctypes.sizeof(state_w10)
            )
        k32.SetPriorityClass(hproc, _ABOVE_NORMAL_PRIORITY_CLASS)
    except Exception as exc:
        logger.debug("Windows RT process mode setup skipped: %s", exc)

    return timer_active


def disable_realtime_process_mode(timer_active: bool) -> None:
    """Release the 1ms Windows multimedia timer request on clean shutdown."""
    if sys.platform != "win32" or not timer_active:
        return
    try:
        ctypes.windll.winmm.timeEndPeriod(1)
    except Exception:
        pass


def register_mmcss_pro_audio() -> Optional[int]:
    """Promote the calling OS thread to Windows MMCSS 'Pro Audio' scheduling class."""
    if sys.platform != "win32":
        return None
    try:
        avrt = ctypes.windll.avrt
        avrt.AvSetMmThreadCharacteristicsW.argtypes = [
            ctypes.c_wchar_p,
            ctypes.POINTER(ctypes.c_uint32),
        ]
        avrt.AvSetMmThreadCharacteristicsW.restype = ctypes.c_void_p
        task_index = ctypes.c_uint32(0)
        handle = avrt.AvSetMmThreadCharacteristicsW("Pro Audio", ctypes.byref(task_index))
        return int(handle) if handle else None
    except Exception:
        return None


def revert_mmcss_pro_audio(handle: Optional[int]) -> None:
    """Revert a previous MMCSS 'Pro Audio' thread registration."""
    if sys.platform != "win32" or not handle:
        return
    try:
        avrt = ctypes.windll.avrt
        avrt.AvRevertMmThreadCharacteristics.argtypes = [ctypes.c_void_p]
        avrt.AvRevertMmThreadCharacteristics.restype = ctypes.c_int
        avrt.AvRevertMmThreadCharacteristics(ctypes.c_void_p(handle))
    except Exception:
        pass
