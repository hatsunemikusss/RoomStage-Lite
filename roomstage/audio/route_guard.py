"""Safe Windows default audio output routing to VB-CABLE with crash recovery.

Inspired by DormCast's DefaultAudioRoute: switches Windows Console & Multimedia
default render endpoints to VB-Audio Virtual Cable (CABLE Input) when broadcasting
starts, persists ownership to disk, and restores the original speaker cleanly on
stop, process exit, or next launch after an unexpected crash.
"""

from __future__ import annotations

import atexit
import ctypes
import json
import logging
from ctypes import POINTER, HRESULT, c_uint, c_void_p, c_wchar_p
from pathlib import Path
from typing import Optional, Tuple

from roomstage.config import get_app_data_dir

logger = logging.getLogger(__name__)

# Windows undocumented IPolicyConfig COM interface (stable Windows 7–11)
CLSID_CPolicyConfigClient = "{870AF99C-171D-4F9E-AF0D-E63DF40C2BC9}"
IID_IPolicyConfig = "{F8679F50-850A-41CF-9C72-430F290290C8}"
IID_IPolicyConfigVista = "{568B9108-44BF-40B4-9006-86AFE5B5A620}"


class DefaultAudioRouteGuard:
    """Manages temporary switching of Windows default playback endpoint to VB-CABLE."""

    def __init__(self, state_path: Optional[Path] = None):
        self.state_path = state_path or (get_app_data_dir() / "route_state.json")
        self._active_virtual_id: Optional[str] = None
        self._original_device_id: Optional[str] = None
        self._original_device_name: Optional[str] = None
        self._switched: bool = False
        atexit.register(self.restore_if_owned)

    @property
    def is_switched(self) -> bool:
        return self._switched

    @property
    def original_device_name(self) -> Optional[str]:
        return self._original_device_name

    def _get_com_interfaces(self):
        import comtypes
        from comtypes import GUID, COMMETHOD, IUnknown
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()

        class IPolicyConfig(IUnknown):
            _iid_ = GUID(IID_IPolicyConfig)
            _methods_ = [
                COMMETHOD([], HRESULT, "GetMixFormat", (["in"], c_wchar_p, "pwstrDeviceId"), (["out"], POINTER(c_void_p), "ppFormat")),
                COMMETHOD([], HRESULT, "GetDeviceFormat", (["in"], c_wchar_p, "pwstrDeviceId"), (["in"], c_uint, "bDefault"), (["out"], POINTER(c_void_p), "ppFormat")),
                COMMETHOD([], HRESULT, "ResetDeviceFormat", (["in"], c_wchar_p, "pwstrDeviceId")),
                COMMETHOD([], HRESULT, "SetDeviceFormat", (["in"], c_wchar_p, "pwstrDeviceId"), (["in"], c_void_p, "pEndpointFormat"), (["in"], c_void_p, "mixFormat")),
                COMMETHOD([], HRESULT, "GetProcessingPeriod", (["in"], c_wchar_p, "pwstrDeviceId"), (["in"], c_uint, "bDefault"), (["out"], POINTER(ctypes.c_int64), "pmftDefaultPeriod"), (["out"], POINTER(ctypes.c_int64), "pmftMinimumPeriod")),
                COMMETHOD([], HRESULT, "SetProcessingPeriod", (["in"], c_wchar_p, "pwstrDeviceId"), (["in"], POINTER(ctypes.c_int64), "pmftPeriod")),
                COMMETHOD([], HRESULT, "GetShareMode", (["in"], c_wchar_p, "pwstrDeviceId"), (["out"], c_void_p, "pMode")),
                COMMETHOD([], HRESULT, "SetShareMode", (["in"], c_wchar_p, "pwstrDeviceId"), (["in"], c_void_p, "mode")),
                COMMETHOD([], HRESULT, "GetPropertyValue", (["in"], c_wchar_p, "pwstrDeviceId"), (["in"], c_void_p, "key"), (["out"], c_void_p, "pv")),
                COMMETHOD([], HRESULT, "SetPropertyValue", (["in"], c_wchar_p, "pwstrDeviceId"), (["in"], c_void_p, "key"), (["in"], c_void_p, "pv")),
                COMMETHOD([], HRESULT, "SetDefaultEndpoint", (["in"], c_wchar_p, "pwstrDeviceId"), (["in"], c_uint, "eRole")),
                COMMETHOD([], HRESULT, "SetEndpointVisibility", (["in"], c_wchar_p, "pwstrDeviceId"), (["in"], c_uint, "bVisible")),
            ]

        policy = comtypes.CoCreateInstance(
            GUID(CLSID_CPolicyConfigClient),
            interface=IPolicyConfig,
            clsctx=comtypes.CLSCTX_ALL,
        )
        return AudioUtilities, policy

    def _get_default_render_endpoint(self) -> Tuple[Optional[str], Optional[str]]:
        try:
            import comtypes
            from pycaw.pycaw import AudioUtilities

            comtypes.CoInitialize()
            dev = AudioUtilities.GetSpeakers()
            if dev is None:
                return None, None
            dev_id = dev.id if hasattr(dev, "id") else dev.GetId()
            name = getattr(dev, "FriendlyName", None)
            if not name:
                for ep in AudioUtilities.GetAllDevices():
                    if getattr(ep, "id", None) == dev_id:
                        name = getattr(ep, "FriendlyName", dev_id)
                        break
            return dev_id, name or dev_id
        except Exception as exc:
            logger.warning("Failed to query default render endpoint: %s", exc)
            return None, None

    def _find_vbcable_render_id(self) -> Tuple[Optional[str], Optional[str]]:
        try:
            import comtypes
            from pycaw.pycaw import AudioUtilities
            from pycaw.constants import EDataFlow, DEVICE_STATE

            comtypes.CoInitialize()
            enumerator = AudioUtilities.GetDeviceEnumerator()
            collection = enumerator.EnumAudioEndpoints(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value)
            count = collection.GetCount()
            for i in range(count):
                imm = collection.Item(i)
                dev = AudioUtilities.CreateDevice(imm)
                fname = (dev.FriendlyName or "").lower()
                if "cable input" in fname and "vb-audio" in fname:
                    return dev.id, dev.FriendlyName
        except Exception as exc:
            logger.warning("Failed to find VB-CABLE Input endpoint: %s", exc)
        return None, None

    def _set_default_endpoint(self, device_id: str) -> bool:
        try:
            _, policy = self._get_com_interfaces()
            # eConsole=0, eMultimedia=1
            policy.SetDefaultEndpoint(device_id, 0)
            policy.SetDefaultEndpoint(device_id, 1)
            return True
        except Exception as exc:
            logger.error("SetDefaultEndpoint(%s) failed: %s", device_id, exc)
            return False

    def _save_state(self, original_id: str, original_name: str, virtual_id: str) -> None:
        payload = {
            "owned": True,
            "original_id": original_id,
            "original_name": original_name,
            "virtual_id": virtual_id,
        }
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _clear_state(self) -> None:
        try:
            if self.state_path.exists():
                self.state_path.unlink()
        except OSError:
            pass

    def recover_from_previous_crash(self) -> Optional[str]:
        """If a previous session crashed while owning Windows default output, restore it now."""
        if not self.state_path.exists():
            return None
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if not data.get("owned"):
                self._clear_state()
                return None
            cur_id, _ = self._get_default_render_endpoint()
            if cur_id == data.get("virtual_id") and data.get("original_id"):
                ok = self._set_default_endpoint(data["original_id"])
                self._clear_state()
                if ok:
                    logger.info("Recovered Windows default speaker: %s", data.get("original_name"))
                    return data.get("original_name")
            else:
                self._clear_state()
        except Exception as exc:
            logger.warning("Crash route recovery failed: %s", exc)
            self._clear_state()
        return None

    def switch_to_vbcable(self) -> Tuple[bool, str]:
        """Switch Windows default render device to CABLE Input if not already active."""
        if self._switched:
            return True, "已处于 VB-CABLE 隔离路由模式"

        vbc_id, vbc_name = self._find_vbcable_render_id()
        if not vbc_id:
            return False, "未检测到 VB-Audio Virtual Cable (CABLE Input)"

        cur_id, cur_name = self._get_default_render_endpoint()
        if cur_id == vbc_id:
            # Already on VB-CABLE externally; do not claim ownership to avoid breaking user's manual setup
            return True, f"系统默认输出已指向 {vbc_name}"

        if not cur_id:
            return False, "无法获取当前默认音频输出设备"

        self._save_state(cur_id, cur_name or "", vbc_id)
        if self._set_default_endpoint(vbc_id):
            self._original_device_id = cur_id
            self._original_device_name = cur_name
            self._active_virtual_id = vbc_id
            self._switched = True
            logger.info("Switched Windows default output: %s -> %s", cur_name, vbc_name)
            return True, f"已自动隔离系统默认输出至 {vbc_name}（原设备：{cur_name}）"

        self._clear_state()
        return False, "切换 Windows 默认输出设备失败"

    def restore_if_owned(self) -> Tuple[bool, str]:
        """Restore original Windows default output device only if we still own the route."""
        if not self._switched:
            return False, "未持有路由切换"
        orig_id = self._original_device_id
        orig_name = self._original_device_name or "原扬声器"
        virt_id = self._active_virtual_id
        self._switched = False
        self._original_device_id = None
        self._active_virtual_id = None

        cur_id, _ = self._get_default_render_endpoint()
        self._clear_state()
        if cur_id == virt_id and orig_id:
            ok = self._set_default_endpoint(orig_id)
            if ok:
                logger.info("Restored Windows default output to %s", orig_name)
                return True, f"已恢复系统默认输出：{orig_name}"
            return False, f"恢复默认输出 {orig_name} 失败"
        return False, "用户已手动更改默认输出，保持当前系统设置"
