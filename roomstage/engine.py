"""Top-level RoomStage Lite runtime engine wiring WASAPI capture, local outputs, acoustic calibrator, and LAN phones."""

from __future__ import annotations

import asyncio
import logging
import secrets
import struct
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
from fastapi import WebSocket

from roomstage.acoustic.calibrator import AcousticCalibrator
from roomstage.audio.capture import AudioCaptureEngine
from roomstage.audio.devices import AudioEndpointInfo, enumerate_audio_devices, find_device_by_id_or_name
from roomstage.audio.local_outputs import LocalOutputManager
from roomstage.audio.route_guard import DefaultAudioRouteGuard
from roomstage.audio.rt_priority import disable_realtime_process_mode, enable_realtime_process_mode
from roomstage.audio.spatial_dsp import (
    PLAYBACK_MODES,
    SPATIAL_PRESETS,
    SPATIAL_ROLES,
    compute_preset_roles,
    has_subwoofer,
    swap_left_right_roles,
)
from roomstage.audio.timeline import MasterTimelineRingBuffer
from roomstage.config import FRAME_SAMPLES, SAMPLE_RATE, RoomStageConfig
from roomstage.logging_utils import setup_logging, write_telemetry_record
from roomstage.media_control import get_now_playing, send_media_command
from roomstage.network.lan import LanInterfaceInfo, MdnsPublisher, list_lan_interfaces, make_qr_data_url
from roomstage.network.protocol import (
    CODEC_ADPCM,
    CODEC_PCM16,
    FRAME_TYPE_CALIBRATION,
    FRAME_TYPE_PLAYBACK,
    pack_audio_frame,
)
from roomstage.network.tls import ensure_lan_certificates
from roomstage.sync.coordinator import SyncCoordinator

logger = logging.getLogger(__name__)

VBCABLE_DOWNLOAD_URL = "https://vb-audio.com/Cable/"


@dataclass
class PhoneClientSession:
    client_id: str
    name: str
    ip: str
    websocket: WebSocket
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=10))
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    playing: bool = False
    volume: float = 1.0
    muted: bool = False
    mic_capable: bool = False
    has_worklet: bool = False
    secure_context: bool = False
    audio_state: str = "idle"
    connected_at: float = field(default_factory=time.time)
    sender_task: Optional[asyncio.Task] = None
    probe_acks: Dict[int, asyncio.Future] = field(default_factory=dict)
    mic_ack: Optional[asyncio.Future] = None
    dropped_frames: int = 0

    def to_summary(self) -> Dict[str, Any]:
        return {
            "client_id": self.client_id,
            "name": self.name,
            "ip": self.ip,
            "playing": self.playing,
            "volume": round(self.volume, 2),
            "muted": self.muted,
            "mic_capable": self.mic_capable,
            "has_worklet": self.has_worklet,
            "secure_context": self.secure_context,
            "audio_state": self.audio_state,
            "dropped_frames": self.dropped_frames,
        }


class RoomStageEngine:
    """Central runtime orchestrating audio capture, multi-output sync, acoustic calibration, and phone clients."""

    def __init__(self, config: Optional[RoomStageConfig] = None):
        self.config = config or RoomStageConfig.load()
        self.timeline = MasterTimelineRingBuffer(sample_rate=self.config.sample_rate, capacity_seconds=4.0)
        self.coordinator = SyncCoordinator(
            safety_margin_ms=self.config.safety_margin_ms,
            min_target_ms=self.config.min_target_ms,
            max_target_ms=self.config.max_target_ms,
        )
        self.route_guard = DefaultAudioRouteGuard()
        self.capture = AudioCaptureEngine(self.timeline, target_sr=self.config.sample_rate)
        self.local_outputs = LocalOutputManager(self.timeline, self.coordinator.get_local_target_delay_ms)
        self.local_outputs.set_master_volume(self.config.master_volume, self.config.master_muted)
        self.local_outputs.apply_loudness_map(self.config.device_loudness_db)
        self.mdns = MdnsPublisher()

        self.calibrator = AcousticCalibrator(
            coordinator=self.coordinator,
            local_outputs=self.local_outputs,
            set_capture_mute=self.capture.set_calibration_mute,
            emit_local_timeline_burst=self._emit_local_timeline_burst,
            emit_phone_timeline_burst=self._emit_phone_timeline_burst,
            restore_phone_sync_params=self._restore_phone_sync_params,
            request_phone_mic=self._request_phone_mic,
            on_status_update=self._on_calibration_status_update,
        )
        self._high_res_timer_active: bool = False

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._broadcasting: bool = False
        self._phones: Dict[str, PhoneClientSession] = {}
        self._dashboards: Set[WebSocket] = set()
        self._telemetry_task: Optional[asyncio.Task] = None

        self._devices_cache: Dict[str, List[AudioEndpointInfo]] = {"render": [], "capture": [], "microphones": []}
        self._lan_interfaces: List[LanInterfaceInfo] = []
        self._route_message: str = ""
        self._recovered_device_notice: Optional[str] = None
        self.ca_cert_path: Optional[Path] = None
        self.server_cert_path: Optional[Path] = None
        self.server_key_path: Optional[Path] = None
        self.save_dialog_callback: Optional[Any] = None
        self.show_window_callback: Optional[Any] = None
        self._spatial_test_lock = asyncio.Lock()
        self._spatial_test_stop = asyncio.Event()
        self._spatial_test_stage: Optional[str] = None
        self._spatial_test_type: Optional[str] = None
        self._spatial_test_task: Optional[asyncio.Task] = None
        self._media_state: Dict[str, Any] = {
            "available": False,
            "title": "",
            "artist": "",
            "album": "",
            "app": "",
            "status": "idle",
        }

        self.capture.add_frame_callback(self._on_capture_frame)

    @property
    def is_broadcasting(self) -> bool:
        return self._broadcasting

    def prepare_certificates(self) -> Tuple[Path, Path, Path]:
        self._lan_interfaces = list_lan_interfaces()
        ips = [i.ip for i in self._lan_interfaces]
        ca_crt, srv_crt, srv_key = ensure_lan_certificates(ips, self.config.mdns_hostname)
        self.ca_cert_path, self.server_cert_path, self.server_key_path = ca_crt, srv_crt, srv_key
        return ca_crt, srv_crt, srv_key

    async def startup(self) -> None:
        self._loop = asyncio.get_running_loop()
        # Request 1ms timer resolution + disable Windows 11 EcoQoS/timer throttling so background
        # WASAPI capture/render callbacks are never starved when the window is minimized.
        self._high_res_timer_active = enable_realtime_process_mode()
        recovered = self.route_guard.recover_from_previous_crash()
        if recovered:
            self._recovered_device_notice = f"已自动恢复上次异常退出前的系统默认输出：{recovered}"
        self.refresh_hardware()
        if not self.config.selected_local_outputs and self._devices_cache["render"]:
            # Default-select the primary non-virtual PC speaker
            for d in self._devices_cache["render"]:
                if not d.is_virtual_cable:
                    self.config.selected_local_outputs = [d.id]
                    break
        await self.refresh_media_state(force_broadcast=False, broadcast=False)
        self._telemetry_task = asyncio.create_task(self._telemetry_loop())

    async def shutdown(self) -> None:
        if self._telemetry_task:
            self._telemetry_task.cancel()
            try:
                await self._telemetry_task
            except asyncio.CancelledError:
                pass
            self._telemetry_task = None

        await self.stop_broadcast()
        # Close all connected phone sockets cleanly
        for phone in list(self._phones.values()):
            try:
                await phone.websocket.send_json({"type": "ended"})
                await phone.websocket.close()
            except Exception:
                pass
        self._phones.clear()
        self.config.calibration_cache.update(self.coordinator.export_calibration_cache())
        self.config.save()
        if self._high_res_timer_active:
            disable_realtime_process_mode(self._high_res_timer_active)
            self._high_res_timer_active = False

    def refresh_hardware(self) -> Dict[str, Any]:
        self._devices_cache = enumerate_audio_devices()
        self._lan_interfaces = list_lan_interfaces()
        if not self.config.selected_lan_ip and self._lan_interfaces:
            self.config.selected_lan_ip = self._lan_interfaces[0].ip
        if not self.config.preferred_mic_device and self._devices_cache["microphones"]:
            self.config.preferred_mic_device = self._devices_cache["microphones"][0].id
        if not self.config.preferred_capture_device and self._devices_cache["capture"]:
            self.config.preferred_capture_device = self._devices_cache["capture"][0].id
        return self.get_hardware_snapshot()

    def is_vbcable_installed(self) -> bool:
        return any(d.is_virtual_cable for d in self._devices_cache["render"]) or any(
            d.is_virtual_cable for d in self._devices_cache["capture"]
        )

    def get_hardware_snapshot(self) -> Dict[str, Any]:
        return {
            "render": [d.to_dict() for d in self._devices_cache["render"]],
            "capture": [d.to_dict() for d in self._devices_cache["capture"]],
            "microphones": [d.to_dict() for d in self._devices_cache["microphones"]],
            "lan_interfaces": [i.to_dict() for i in self._lan_interfaces],
            "vbcable_installed": self.is_vbcable_installed(),
            "vbcable_download_url": VBCABLE_DOWNLOAD_URL,
        }

    def get_selected_lan_ip(self) -> str:
        if self.config.selected_lan_ip:
            for iface in self._lan_interfaces:
                if iface.ip == self.config.selected_lan_ip:
                    return iface.ip
        if self._lan_interfaces:
            return self._lan_interfaces[0].ip
        return "127.0.0.1"

    def get_join_links(self) -> Dict[str, Any]:
        ip = self.get_selected_lan_ip()
        tok = self.config.join_token
        https_ip = f"https://{ip}:{self.config.https_port}/#join={tok}"
        http_ip = f"http://{ip}:{self.config.http_port}/#join={tok}"
        https_mdns = f"https://{self.config.mdns_hostname}.local:{self.config.https_port}/#join={tok}"
        return {
            "lan_ip": ip,
            "https_url": https_ip,
            "http_url": http_ip,
            "mdns_url": https_mdns,
            "https_qr": make_qr_data_url(https_ip),
            "http_qr": make_qr_data_url(http_ip),
            "mdns_qr": make_qr_data_url(https_mdns),
            "ca_url": f"http://{ip}:{self.config.http_port}/ca.crt",
        }

    def _resolve_selected_local_devices(self) -> List[AudioEndpointInfo]:
        out: List[AudioEndpointInfo] = []
        render_list = self._devices_cache["render"]
        for ident in self.config.selected_local_outputs:
            dev = find_device_by_id_or_name(render_list, ident)
            if dev and not dev.is_virtual_cable:
                out.append(dev)
        return out

    async def start_broadcast(self) -> Dict[str, Any]:
        if self._broadcasting:
            return {"ok": True, "message": "同步广播已在运行"}

        self.refresh_hardware()
        route_msg = ""
        if self.config.auto_route_vbcable:
            if self.is_vbcable_installed():
                ok, msg = self.route_guard.switch_to_vbcable()
                route_msg = msg
                if ok:
                    # Re-enumerate briefly so capture indices remain consistent
                    self.refresh_hardware()
            else:
                route_msg = "未检测到 VB-CABLE 虚拟声卡，已回退至普通本机回环捕获（推荐安装 VB-Audio Virtual Cable 以消除本机双重回声）"
        self._route_message = route_msg

        capture_dev = find_device_by_id_or_name(self._devices_cache["capture"], self.config.preferred_capture_device)
        # When auto-routing Windows default output to CABLE Input, prefer CABLE Input [Loopback]
        # (never CABLE In 16ch or CABLE Output which can fail with WASAPI -9999).
        if self.config.auto_route_vbcable and (
            capture_dev is None
            or "16ch" in capture_dev.name.lower()
            or "cable output" in capture_dev.name.lower()
        ):
            vbc_in = find_device_by_id_or_name(self._devices_cache["capture"], "CABLE Input")
            capture_dev = vbc_in or capture_dev
            if capture_dev:
                self.config.preferred_capture_device = capture_dev.id
        if capture_dev is None and self._devices_cache["capture"]:
            capture_dev = self._devices_cache["capture"][0]
        if capture_dev is None:
            self.route_guard.restore_if_owned()
            return {"ok": False, "message": "未找到可用的音频捕获/回环设备"}

        self.timeline.reset()
        self.local_outputs.reset_all_tracking()
        selected_local = self._resolve_selected_local_devices()
        for dev in selected_local:
            cached = self.config.calibration_cache.get(dev.id)
            trim = self.config.local_trims_ms.get(dev.id, 0.0)
            self.coordinator.register_device(dev.id, dev.name, "local", cached_cal=cached, manual_trim_ms=trim)

        self.capture.start(capture_dev)
        self.local_outputs.sync_devices(selected_local, self.config.local_volumes)
        for dev in selected_local:
            if self.config.local_muted.get(dev.id, False):
                self.local_outputs.set_volume(dev.id, self.config.local_volumes.get(dev.id, 1.0), True)
        self.mdns.start(self.config.mdns_hostname, self.get_selected_lan_ip(), self.config.https_port)
        self._broadcasting = True
        await self._sync_all_spatial_targets(notify_phones=True)
        self.config.save()
        await self._broadcast_dashboard_state()
        return {"ok": True, "message": f"已启动同步播放（捕获：{capture_dev.name}）", "route_message": route_msg}

    async def stop_broadcast(self) -> Dict[str, Any]:
        if self._spatial_test_task and not self._spatial_test_task.done():
            await self.stop_spatial_channel_test()
        if self.calibrator.is_running:
            await self.calibrator.cancel()
        self.capture.stop()
        self.local_outputs.stop_all()
        self.mdns.stop()
        _, restore_msg = self.route_guard.restore_if_owned()
        self._route_message = restore_msg
        self._broadcasting = False
        for dev_id in list(self.coordinator.snapshot()["devices"]):
            if dev_id["device_type"] == "local":
                self.coordinator.unregister_device(dev_id["device_id"])
        self.config.calibration_cache.update(self.coordinator.export_calibration_cache())
        self.config.save()
        await self._broadcast_dashboard_state()
        return {"ok": True, "message": "已停止同步播放", "route_message": restore_msg}

    async def update_local_outputs(self, device_ids: List[str]) -> Dict[str, Any]:
        self.config.selected_local_outputs = list(dict.fromkeys(device_ids))
        self.config.save()
        selected = self._resolve_selected_local_devices()
        want_ids = {d.id for d in selected}

        # Sync coordinator local devices
        snap = self.coordinator.snapshot()
        for d in snap["devices"]:
            if d["device_type"] == "local" and d["device_id"] not in want_ids:
                self.coordinator.unregister_device(d["device_id"])
        for dev in selected:
            cached = self.config.calibration_cache.get(dev.id)
            trim = self.config.local_trims_ms.get(dev.id, 0.0)
            self.coordinator.register_device(dev.id, dev.name, "local", cached_cal=cached, manual_trim_ms=trim)

        if self._broadcasting:
            self.local_outputs.sync_devices(selected, self.config.local_volumes)
        await self._sync_all_spatial_targets(notify_phones=True)
        await self._broadcast_dashboard_state()
        return {"ok": True, "selected": [d.id for d in selected]}

    async def set_local_volume(self, device_id: str, volume: float, muted: Optional[bool] = None) -> None:
        v = float(max(0.0, min(1.5, volume)))
        self.config.local_volumes[device_id] = v
        if muted is not None:
            self.config.local_muted[device_id] = bool(muted)
        self.local_outputs.set_volume(device_id, v, muted)
        self.config.save()
        await self._broadcast_dashboard_state()

    async def set_phone_volume(self, client_id: str, volume: float, muted: Optional[bool] = None) -> Dict[str, Any]:
        v = float(max(0.0, min(1.5, volume)))
        self.config.phone_volumes[client_id] = v
        if muted is not None:
            self.config.phone_muted[client_id] = bool(muted)
        phone = self._phones.get(client_id)
        if phone is not None:
            phone.volume = v
            if muted is not None:
                phone.muted = bool(muted)
            await self._ws_send_json(
                phone,
                {"type": "volume", "volume": phone.volume, "muted": phone.muted},
            )
        self.config.save()
        await self._broadcast_dashboard_state()
        return {"ok": True, "volume": v, "muted": self.config.phone_muted.get(client_id, False)}

    async def set_master_volume(self, volume: float, muted: Optional[bool] = None) -> Dict[str, Any]:
        v = float(max(0.0, min(1.5, volume)))
        self.config.master_volume = v
        if muted is not None:
            self.config.master_muted = bool(muted)
        self.local_outputs.set_master_volume(v, self.config.master_muted)
        payload = {"type": "master-volume", "volume": v, "muted": self.config.master_muted}
        for phone in list(self._phones.values()):
            try:
                await self._ws_send_json(phone, payload)
            except Exception:
                pass
        self.config.save()
        await self._broadcast_dashboard_state()
        return {"ok": True, "volume": v, "muted": self.config.master_muted}

    async def refresh_media_state(self, force_broadcast: bool = False, broadcast: bool = True) -> Dict[str, Any]:
        latest = await get_now_playing()
        changed = latest != self._media_state
        self._media_state = latest
        if broadcast and (changed or force_broadcast) and self._phones:
            payload = {"type": "media-state", "media": latest}
            for phone in list(self._phones.values()):
                try:
                    await self._ws_send_json(phone, payload)
                except Exception:
                    pass
        return latest

    async def control_media(self, action: str) -> Dict[str, Any]:
        res = await send_media_command(action)
        if isinstance(res.get("media"), dict):
            self._media_state = res["media"]
            payload = {"type": "media-state", "media": self._media_state}
            for phone in list(self._phones.values()):
                try:
                    await self._ws_send_json(phone, payload)
                except Exception:
                    pass
        await self._broadcast_dashboard_state()
        return res

    # ---------------- Spatial Playback Mode & Channel Roles ----------------

    def _list_active_spatial_devices(self) -> List[Dict[str, Any]]:
        devs: List[Dict[str, Any]] = []
        for d in self._resolve_selected_local_devices():
            devs.append(
                {
                    "device_id": d.id,
                    "device_name": self.config.device_aliases.get(d.id, d.name),
                    "device_type": "local",
                }
            )
        for cid, phone in self._phones.items():
            devs.append(
                {
                    "device_id": cid,
                    "device_name": phone.name,
                    "device_type": "phone",
                }
            )
        return devs

    def _resolve_spatial_role_map(self, devs: Optional[List[Dict[str, Any]]] = None) -> Dict[str, str]:
        active = devs if devs is not None else self._list_active_spatial_devices()
        if not active:
            return {}
        if self.config.playback_mode != "multi_stereo":
            return {d["device_id"]: "FULL" for d in active}

        if self.config.spatial_preset == "auto":
            computed = compute_preset_roles(active, "auto")
            self.config.device_roles.update(computed)
            return computed

        # Preserve saved roles for known devices; auto-assign sensible defaults for newly joined ones
        roles: Dict[str, str] = {}
        missing: List[Dict[str, Any]] = []
        for d in active:
            r = self.config.device_roles.get(d["device_id"])
            if r in SPATIAL_ROLES:
                roles[d["device_id"]] = r
            else:
                missing.append(d)

        if missing:
            if not roles:
                computed = compute_preset_roles(active, self.config.spatial_preset)
                roles.update(computed)
                self.config.device_roles.update(computed)
            else:
                # Assign missing devices by alternating L / R (or SUB if 3rd device and no SUB yet)
                for d in missing:
                    existing_vals = list(roles.values())
                    if len(existing_vals) == 1 and existing_vals[0] == "L":
                        assigned = "R"
                    elif len(existing_vals) == 1 and existing_vals[0] == "R":
                        assigned = "L"
                    elif len(existing_vals) == 2 and "SUB" not in existing_vals and "L" in existing_vals and "R" in existing_vals:
                        assigned = "SUB"
                    else:
                        l_cnt = sum(1 for v in existing_vals if v == "L")
                        r_cnt = sum(1 for v in existing_vals if v == "R")
                        assigned = "L" if l_cnt <= r_cnt else "R"
                    roles[d["device_id"]] = assigned
                    self.config.device_roles[d["device_id"]] = assigned
        return roles

    def build_spatial_state(self) -> Dict[str, Any]:
        devs = self._list_active_spatial_devices()
        roles = self._resolve_spatial_role_map(devs)
        mode = self.config.playback_mode if self.config.playback_mode in PLAYBACK_MODES else "whole_home"
        has_sub = (mode == "multi_stereo") and has_subwoofer(roles.values())
        return {
            "mode": mode,
            "preset": self.config.spatial_preset,
            "crossover_hz": round(float(self.config.crossover_hz), 1),
            "satellite_hpf": bool(self.config.satellite_hpf),
            "has_sub": has_sub,
            "roles": roles,
            "loudness_db": {d["device_id"]: round(float(self.config.device_loudness_db.get(d["device_id"], 0.0)), 1) for d in devs},
            "active_count": len(devs),
            "testing_stage": self._spatial_test_stage,
            "testing_type": self._spatial_test_type,
            "devices": [
                {
                    "device_id": d["device_id"],
                    "device_name": d["device_name"],
                    "device_type": d["device_type"],
                    "role": roles.get(d["device_id"], "FULL"),
                    "loudness_db": round(float(self.config.device_loudness_db.get(d["device_id"], 0.0)), 1),
                }
                for d in devs
            ],
        }

    def get_phone_spatial_payload(self, client_id: str) -> Dict[str, Any]:
        sp = self.build_spatial_state()
        role = sp["roles"].get(client_id, "FULL") if sp["mode"] == "multi_stereo" else "FULL"
        return {
            "mode": sp["mode"],
            "role": role,
            "hasSub": sp["has_sub"],
            "crossoverHz": sp["crossover_hz"],
            "satelliteHpf": sp["satellite_hpf"],
        }

    async def _sync_all_spatial_targets(self, notify_phones: bool = True) -> Dict[str, Any]:
        sp = self.build_spatial_state()
        self.local_outputs.apply_spatial_configs(
            mode=sp["mode"],
            role_map=sp["roles"],
            has_sub=sp["has_sub"],
            crossover_hz=sp["crossover_hz"],
            satellite_hpf=sp["satellite_hpf"],
        )
        if notify_phones:
            for cid, phone in list(self._phones.items()):
                role = sp["roles"].get(cid, "FULL") if sp["mode"] == "multi_stereo" else "FULL"
                try:
                    await self._ws_send_json(
                        phone,
                        {
                            "type": "spatial-config",
                            "mode": sp["mode"],
                            "role": role,
                            "hasSub": sp["has_sub"],
                            "crossoverHz": sp["crossover_hz"],
                            "satelliteHpf": sp["satellite_hpf"],
                        },
                    )
                except Exception:
                    pass
        return sp

    async def set_playback_mode(self, mode: str, preset: Optional[str] = None) -> Dict[str, Any]:
        if mode not in PLAYBACK_MODES:
            return {"ok": False, "message": f"不支持的播放模式: {mode}"}
        self.config.playback_mode = mode
        if preset in SPATIAL_PRESETS:
            self.config.spatial_preset = preset
            if mode == "multi_stereo" and preset != "custom":
                devs = self._list_active_spatial_devices()
                computed = compute_preset_roles(devs, preset)
                self.config.device_roles.update(computed)
        elif mode == "multi_stereo":
            # Ensure active devices have a valid assignment immediately on entering multi_stereo
            devs = self._list_active_spatial_devices()
            if devs and not any(d["device_id"] in self.config.device_roles for d in devs):
                self.config.device_roles.update(compute_preset_roles(devs, self.config.spatial_preset))
        sp = await self._sync_all_spatial_targets(notify_phones=True)
        self.config.save()
        await self._broadcast_dashboard_state()
        logger.info("Playback mode set to %s (preset=%s, roles=%s)", sp["mode"], sp["preset"], sp["roles"])
        return {"ok": True, "spatial": sp}

    async def apply_spatial_preset(self, preset: str) -> Dict[str, Any]:
        if preset not in SPATIAL_PRESETS or preset == "custom":
            return {"ok": False, "message": f"不支持的空间预设: {preset}"}
        self.config.playback_mode = "multi_stereo"
        self.config.spatial_preset = preset
        devs = self._list_active_spatial_devices()
        computed = compute_preset_roles(devs, preset)
        self.config.device_roles.update(computed)
        sp = await self._sync_all_spatial_targets(notify_phones=True)
        self.config.save()
        await self._broadcast_dashboard_state()
        logger.info("Applied spatial preset '%s': %s", preset, sp["roles"])
        return {"ok": True, "spatial": sp}

    async def set_device_role(self, device_id: str, role: str) -> Dict[str, Any]:
        clean_role = str(role or "").upper()
        if clean_role not in SPATIAL_ROLES:
            return {"ok": False, "message": f"不支持的声道角色: {role}"}
        self.config.playback_mode = "multi_stereo"
        self.config.spatial_preset = "custom"
        self.config.device_roles[device_id] = clean_role
        sp = await self._sync_all_spatial_targets(notify_phones=True)
        self.config.save()
        await self._broadcast_dashboard_state()
        logger.info("Device %s spatial role -> %s", device_id, clean_role)
        return {"ok": True, "spatial": sp}

    async def swap_stereo_channels(self) -> Dict[str, Any]:
        devs = self._list_active_spatial_devices()
        current = self._resolve_spatial_role_map(devs)
        swapped = swap_left_right_roles(current)
        self.config.playback_mode = "multi_stereo"
        self.config.spatial_preset = "custom"
        self.config.device_roles.update(swapped)
        sp = await self._sync_all_spatial_targets(notify_phones=True)
        self.config.save()
        await self._broadcast_dashboard_state()
        logger.info("Swapped stereo L/R channels: %s", sp["roles"])
        return {"ok": True, "spatial": sp}

    async def set_spatial_crossover(
        self,
        crossover_hz: Optional[float] = None,
        satellite_hpf: Optional[bool] = None,
    ) -> Dict[str, Any]:
        if crossover_hz is not None:
            self.config.crossover_hz = float(max(60.0, min(200.0, crossover_hz)))
        if satellite_hpf is not None:
            self.config.satellite_hpf = bool(satellite_hpf)
        sp = await self._sync_all_spatial_targets(notify_phones=True)
        self.config.save()
        await self._broadcast_dashboard_state()
        return {"ok": True, "spatial": sp}

    async def set_device_loudness_db(self, device_id: str, db: float) -> Dict[str, Any]:
        clamped = round(float(max(-12.0, min(6.0, db))), 1)
        self.config.device_loudness_db[device_id] = clamped
        if device_id in self._phones:
            try:
                await self._ws_send_json(self._phones[device_id], {"type": "loudness-trim", "db": clamped})
            except Exception:
                pass
        else:
            self.local_outputs.set_loudness_db(device_id, clamped)
        self.config.save()
        await self._broadcast_dashboard_state()
        return {"ok": True, "device_id": device_id, "db": clamped}

    async def reset_all_loudness_db(self) -> Dict[str, Any]:
        self.config.device_loudness_db.clear()
        self.local_outputs.apply_loudness_map({})
        for phone in list(self._phones.values()):
            try:
                await self._ws_send_json(phone, {"type": "loudness-trim", "db": 0.0})
            except Exception:
                pass
        self.config.save()
        await self._broadcast_dashboard_state()
        return {"ok": True}

    @staticmethod
    def _build_bandlimited_pink_noise(lo_hz: float, hi_hz: float, dur_s: float = 1.1, rms: float = 0.22, seed: int = 2026) -> np.ndarray:
        """Synthesize standing-wave-resistant equal-energy band-limited pink noise for loudness matching."""
        sr = SAMPLE_RATE
        n = int(sr * dur_s)
        rng = np.random.default_rng(seed)
        white = rng.standard_normal(n)
        spec = np.fft.rfft(white)
        freqs = np.fft.rfftfreq(n, d=1.0 / sr)
        mask = (freqs >= lo_hz) & (freqs <= hi_hz)
        pink_weight = np.zeros_like(freqs)
        pink_weight[mask] = 1.0 / np.sqrt(np.maximum(freqs[mask], 1.0))
        sig = np.fft.irfft(spec * pink_weight, n=n).astype(np.float32)
        cur_rms = float(np.sqrt(np.mean(sig * sig) + 1e-12))
        sig = np.clip(sig * (rms / cur_rms), -0.92, 0.92)
        fade_n = min(int(sr * 0.035), n // 4)
        if fade_n > 1:
            ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, fade_n, dtype=np.float32))
            sig[:fade_n] *= ramp
            sig[-fade_n:] *= ramp[::-1]
        return sig

    @staticmethod
    def _build_spatial_test_segment(kind: str) -> Tuple[str, np.ndarray]:
        """Synthesize a stereo float32 test clip designed to exercise real spatial DSP channels."""
        sr = SAMPLE_RATE

        def _two_note(f1: float, f2: float, dur_s: float = 0.72, amp: float = 0.52) -> np.ndarray:
            half = int(sr * (dur_s * 0.5))
            t = np.arange(half, dtype=np.float32) / sr
            env = np.minimum(1.0, t / 0.015) * np.exp(-t * 4.8)
            n1 = (amp * (np.sin(2.0 * np.pi * f1 * t) + 0.35 * np.sin(2.0 * np.pi * (f1 * 2.0) * t)) * env).astype(np.float32)
            n2 = (amp * (np.sin(2.0 * np.pi * f2 * t) + 0.35 * np.sin(2.0 * np.pi * (f2 * 2.0) * t)) * env).astype(np.float32)
            return np.concatenate((n1, n2))

        if kind == "left":
            s = _two_note(523.25, 659.25)
            return ("L", np.column_stack((s, np.zeros_like(s))))
        if kind == "right":
            s = _two_note(659.25, 783.99)
            return ("R", np.column_stack((np.zeros_like(s), s)))
        if kind == "pink_left":
            s = RoomStageEngine._build_bandlimited_pink_noise(250.0, 3500.0, dur_s=1.1, rms=0.22, seed=2026)
            return ("L", np.column_stack((s, np.zeros_like(s))))
        if kind == "pink_right":
            s = RoomStageEngine._build_bandlimited_pink_noise(250.0, 3500.0, dur_s=1.1, rms=0.22, seed=2026)
            return ("R", np.column_stack((np.zeros_like(s), s)))
        if kind == "pink_sub":
            s = RoomStageEngine._build_bandlimited_pink_noise(42.0, 95.0, dur_s=1.1, rms=0.34, seed=2027)
            return ("SUB", np.column_stack((s, s)))
        if kind == "pink_sat":
            s = RoomStageEngine._build_bandlimited_pink_noise(250.0, 2400.0, dur_s=1.1, rms=0.22, seed=2028)
            return ("L_R", np.column_stack((s, s)))
        if kind == "bass":
            # Pure sub-bass pulses (60Hz then 75Hz) strictly below crossover to isolate SUB vs HPF satellites
            half = int(sr * 0.52)
            t = np.arange(half, dtype=np.float32) / sr
            fade_n = int(sr * 0.04)
            env = np.ones(half, dtype=np.float32)
            env[:fade_n] = np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
            env[-fade_n:] = np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
            b1 = (0.78 * np.sin(2.0 * np.pi * 60.0 * t) * env).astype(np.float32)
            b2 = (0.78 * np.sin(2.0 * np.pi * 75.0 * t) * env).astype(np.float32)
            s = np.concatenate((b1, b2))
            return ("SUB", np.column_stack((s, s)))
        if kind == "center":
            s = _two_note(587.33, 880.0)
            return ("C", np.column_stack((s, s)))
        if kind == "surround":
            # Anti-phase stereo (L = +s, R = -s) cancels on C/SUB and strongly excites Hafler SL/SR
            s = _two_note(440.0, 659.25, amp=0.55)
            return ("SL_SR", np.column_stack((s, -s)))
        raise ValueError(f"Unknown spatial test kind: {kind}")

    async def stop_spatial_channel_test(self) -> Dict[str, Any]:
        self._spatial_test_stop.set()
        task = self._spatial_test_task
        if task and not task.done():
            try:
                await asyncio.wait_for(task, timeout=2.0)
            except Exception:
                task.cancel()
        self._spatial_test_task = None
        self._spatial_test_stage = None
        self._spatial_test_type = None
        await self._broadcast_dashboard_state()
        return {"ok": True, "message": "已停止声道响度测试"}

    async def play_spatial_channel_test(self, test_type: str = "sweep") -> Dict[str, Any]:
        """Stream a real stereo channel/subwoofer test through the LIVE spatial DSP path (NOT bypassed).

        Supports one-shot tests (`left`, `right`, `bass`, `center`, `surround`, `sweep`) and
        continuous looping loudness-matching pink noise (`loop_lr`, `loop_sub`).
        """
        if self.calibrator.is_running:
            return {"ok": False, "message": "请等待当前声学对齐完成"}
        valid = ("left", "right", "bass", "center", "surround", "sweep", "loop_lr", "loop_sub")
        kind = str(test_type or "sweep").lower()
        if kind not in valid:
            return {"ok": False, "message": f"不支持的声道测试类型: {test_type}"}

        # Stop any active test cleanly before starting a new one
        if self._spatial_test_task and not self._spatial_test_task.done():
            await self.stop_spatial_channel_test()
        elif self._spatial_test_lock.locked():
            self._spatial_test_stop.set()
            await asyncio.sleep(0.08)

        is_loop = kind in ("loop_lr", "loop_sub")
        self._spatial_test_stop.clear()

        async def _run_test_body() -> None:
            async with self._spatial_test_lock:
                self._spatial_test_type = kind
                self.refresh_hardware()
                selected_local = self._resolve_selected_local_devices()
                temp_started = False
                if not self._broadcasting and selected_local:
                    for dev in selected_local:
                        cached = self.config.calibration_cache.get(dev.id)
                        trim = self.config.local_trims_ms.get(dev.id, 0.0)
                        alias = self.config.device_aliases.get(dev.id, dev.name)
                        self.coordinator.register_device(dev.id, alias, "local", cached_cal=cached, manual_trim_ms=trim)
                    self.local_outputs.sync_devices(selected_local, self.config.local_volumes)
                    for dev in selected_local:
                        if self.config.local_muted.get(dev.id, False):
                            self.local_outputs.set_volume(dev.id, self.config.local_volumes.get(dev.id, 1.0), True)
                    temp_started = True

                await self._sync_all_spatial_targets(notify_phones=True)
                self.local_outputs.apply_loudness_map(self.config.device_loudness_db)
                for phone in list(self._phones.values()):
                    await self._restore_phone_sync_params(phone.client_id)
                if temp_started:
                    await asyncio.sleep(0.12)

                if kind == "sweep":
                    base_stages = ["left", "right", "bass", "center", "surround"]
                elif kind == "loop_lr":
                    base_stages = ["pink_left", "pink_right"]
                elif kind == "loop_sub":
                    base_stages = ["pink_sub", "pink_sat"]
                else:
                    base_stages = [kind]

                cached_segments = [self._build_spatial_test_segment(s) for s in base_stages]
                silence = np.zeros((FRAME_SAMPLES, 2), dtype=np.float32)

                self.capture.set_output_suspended(True)
                try:
                    self.timeline.reset()
                    self.local_outputs.reset_all_tracking()
                    sample_idx = 0
                    seq = 1
                    wall_start = time.perf_counter()
                    t_cur = wall_start * 1000.0
                    frame_idx = 0

                    async def _send_stereo_frame(frame: np.ndarray) -> None:
                        nonlocal sample_idx, seq, t_cur, frame_idx
                        _, sm_pts = self.timeline.write(frame, pts_ms=t_cur)
                        pkt = pack_audio_frame(
                            frame,
                            seq=seq,
                            capture_pts_ms=sm_pts,
                            sample_index=sample_idx,
                            frame_type=FRAME_TYPE_PLAYBACK,
                            codec=CODEC_PCM16,
                        )
                        for phone in list(self._phones.values()):
                            if phone.playing:
                                try:
                                    await self._ws_send_bytes(phone, pkt)
                                except Exception:
                                    pass
                        seq += 1
                        sample_idx += FRAME_SAMPLES
                        t_cur += 20.0
                        frame_idx += 1
                        await self._pace_sleep(wall_start, frame_idx)

                    # Leading silence (460ms) so all outputs lock cleanly onto T_common
                    for _ in range(23):
                        if self._spatial_test_stop.is_set():
                            break
                        await _send_stereo_frame(silence)

                    # Loop up to 40 cycles (~96s safety cap) for loop_lr / loop_sub, or 1 cycle for one-shot
                    max_cycles = 40 if is_loop else 1
                    for _cycle in range(max_cycles):
                        if self._spatial_test_stop.is_set():
                            break
                        for st_idx, (stage_tag, stereo_clip) in enumerate(cached_segments):
                            if self._spatial_test_stop.is_set():
                                break
                            self._spatial_test_stage = stage_tag
                            await self._broadcast_dashboard_state()

                            off = 0
                            total = stereo_clip.shape[0]
                            while off < total and not self._spatial_test_stop.is_set():
                                chunk = stereo_clip[off : off + FRAME_SAMPLES]
                                if chunk.shape[0] < FRAME_SAMPLES:
                                    pad = np.zeros((FRAME_SAMPLES, 2), dtype=np.float32)
                                    pad[: chunk.shape[0]] = chunk
                                    chunk = pad
                                await _send_stereo_frame(chunk)
                                off += FRAME_SAMPLES

                            gap_frames = 10 if (is_loop or st_idx < len(cached_segments) - 1) else 0
                            for _ in range(gap_frames):
                                if self._spatial_test_stop.is_set():
                                    break
                                await _send_stereo_frame(silence)

                    # Trailing silence (~560ms) when finishing naturally
                    if not self._spatial_test_stop.is_set():
                        for _ in range(28):
                            if self._spatial_test_stop.is_set():
                                break
                            await _send_stereo_frame(silence)
                finally:
                    self._spatial_test_stage = None
                    self._spatial_test_type = None
                    self.timeline.reset()
                    self.local_outputs.reset_all_tracking()
                    self.capture.set_output_suspended(False)
                    if temp_started and not self._broadcasting:
                        self.local_outputs.stop_all()
                    await self._broadcast_dashboard_state()

        if is_loop:
            self._spatial_test_task = asyncio.create_task(_run_test_body())
            msg = (
                "已开启「左↔右等能量粉红噪声交替循环」，请一边听一边拖动下方响度校准滑块（dB）直到左右响度完全一致"
                if kind == "loop_lr"
                else "已开启「低音↔主箱粉红噪声交替循环」，请拖动下方低音/主箱响度滑块（dB）平衡低频量感"
            )
            return {"ok": True, "looping": True, "test_type": kind, "message": msg}

        await _run_test_body()
        label_map = {
            "left": "左声道 (L)",
            "right": "右声道 (R)",
            "bass": "重低音 (SUB ≤80Hz)",
            "center": "中置同相 (C)",
            "surround": "环绕差模 (SL/SR)",
            "sweep": "全声道巡检 (L → R → SUB → C → SL/SR)",
        }
        return {"ok": True, "looping": False, "test_type": kind, "message": f"已完成 {label_map[kind]} 播放测试"}

    async def rename_device(self, device_id: str, new_name: str) -> Dict[str, Any]:
        clean = str(new_name or "").strip()[:48]
        if not clean:
            return {"ok": False, "message": "名称不能为空"}
        self.config.device_aliases[device_id] = clean
        phone = self._phones.get(device_id)
        if phone is not None:
            phone.name = clean
            self.coordinator.register_device(device_id, clean, "phone")
        else:
            dev = find_device_by_id_or_name(self._devices_cache["render"], device_id)
            if dev is not None:
                self.coordinator.register_device(device_id, clean, "local")
        if device_id in self.config.calibration_cache:
            self.config.calibration_cache[device_id]["device_name"] = clean
        self.config.save()
        await self._broadcast_dashboard_state()
        return {"ok": True, "name": clean}

    async def disconnect_phone(self, client_id: str) -> Dict[str, Any]:
        phone = self._phones.get(client_id)
        if phone is None:
            return {"ok": False, "message": "设备不在线"}
        try:
            await self._ws_send_json(phone, {"type": "kicked", "message": "已被主机端移除连接"})
            await phone.websocket.close(code=1000)
        except Exception:
            pass
        await self.unregister_phone_client(client_id)
        return {"ok": True}

    async def set_device_trim(self, device_id: str, trim_ms: float) -> None:
        st = self.coordinator.set_manual_trim(device_id, trim_ms)
        if st:
            self.config.local_trims_ms[device_id] = st.manual_trim_ms
            if device_id in self._phones:
                await self._send_phone_sync_update(self._phones[device_id])
            self.config.save()
            await self._broadcast_dashboard_state()

    async def start_acoustic_calibration(
        self,
        mic_mode: str = "local",  # "local" | "phone"
        mic_device_id: Optional[str] = None,
        bursts_per_device: int = 3,
        target_device_ids: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        self.refresh_hardware()
        selected_local = self._resolve_selected_local_devices()
        target_filter = set(target_device_ids) if target_device_ids else None
        is_subset = target_filter is not None

        # Ensure selected local outputs (or the specific local target) are running
        cal_local_devices = [
            d for d in selected_local
            if target_filter is None or d.id in target_filter
        ]
        # Also allow calibrating a physical local output even if not yet checked in selected_local
        if target_filter is not None:
            existing_ids = {d.id for d in cal_local_devices}
            for dev_id in target_filter:
                if dev_id not in existing_ids and dev_id not in self._phones:
                    found = find_device_by_id_or_name(self._devices_cache["render"], dev_id)
                    if found and not found.is_virtual_cable:
                        cal_local_devices.append(found)

        if cal_local_devices:
            for dev in cal_local_devices:
                cached = self.config.calibration_cache.get(dev.id)
                trim = self.config.local_trims_ms.get(dev.id, 0.0)
                alias = self.config.device_aliases.get(dev.id, dev.name)
                self.coordinator.register_device(dev.id, alias, "local", cached_cal=cached, manual_trim_ms=trim)
            sync_pool = list({d.id: d for d in (selected_local + cal_local_devices)}.values())
            self.local_outputs.sync_devices(sync_pool, self.config.local_volumes)
            for dev in sync_pool:
                if self.config.local_muted.get(dev.id, False):
                    self.local_outputs.set_volume(dev.id, self.config.local_volumes.get(dev.id, 1.0), True)
            await asyncio.sleep(0.25)

        local_mic: Optional[AudioEndpointInfo] = None
        remote_mic_id: Optional[str] = None
        if mic_mode == "phone":
            if mic_device_id and mic_device_id in self._phones:
                remote_mic_id = mic_device_id
            else:
                for p in self._phones.values():
                    if p.mic_capable:
                        remote_mic_id = p.client_id
                        break
            if not remote_mic_id:
                return {"ok": False, "message": "未找到可用的 HTTPS 手机麦克风，请先用手机扫码打开 HTTPS 页面"}
        else:
            local_mic = find_device_by_id_or_name(
                self._devices_cache["microphones"],
                mic_device_id or self.config.preferred_mic_device,
            )
            if local_mic is None and self._devices_cache["microphones"]:
                local_mic = self._devices_cache["microphones"][0]
            if local_mic is None:
                return {"ok": False, "message": "未检测到电脑本机麦克风，可切换为「手机麦克风」进行声学对齐"}
            self.config.preferred_mic_device = local_mic.id
            self.config.save()

        phone_targets = [
            (p.client_id, p.name)
            for p in self._phones.values()
            if (target_filter is None or p.client_id in target_filter)
            and (p.playing or target_filter is not None or p.client_id != remote_mic_id)
        ]

        if not cal_local_devices and not phone_targets:
            return {"ok": False, "message": "未找到指定的待校准设备"}

        started = await self.calibrator.start_calibration(
            local_devices=cal_local_devices,
            phone_devices=phone_targets,
            local_mic=local_mic,
            remote_mic_client_id=remote_mic_id,
            bursts_per_device=bursts_per_device,
            preserve_other_results=is_subset,
            existing_mic_baseline_ms=(self.config.last_mic_baseline_ms if is_subset else None),
        )
        return {"ok": started, "status": self.calibrator.status.to_dict()}

    def _on_calibration_status_update(self, status_dict: Dict[str, Any]) -> None:
        if status_dict.get("stage") == "completed":
            self.config.last_mic_baseline_ms = self.calibrator.last_mic_baseline_ms
            self.config.calibration_cache.update(self.coordinator.export_calibration_cache())
            self.config.save()
            if self._loop and self._loop.is_running():
                for phone in list(self._phones.values()):
                    asyncio.run_coroutine_threadsafe(self._send_phone_sync_update(phone), self._loop)
        if not self._broadcasting and not status_dict.get("running"):
            self.local_outputs.stop_all()
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._broadcast_dashboard_state(), self._loop)

    def _on_capture_frame(self, frame: np.ndarray, sample_idx: int, pts_ms: float, seq: int) -> None:
        """Called on WASAPI capture thread every 20ms."""
        if self.calibrator.is_running or not self._phones or self._loop is None:
            return
        codec = CODEC_ADPCM if self.config.codec == "adpcm" else CODEC_PCM16
        packet = pack_audio_frame(
            frame,
            seq=seq,
            capture_pts_ms=pts_ms,
            sample_index=sample_idx,
            frame_type=FRAME_TYPE_PLAYBACK,
            codec=codec,
            burst_id=0,
        )
        self._loop.call_soon_threadsafe(self._enqueue_audio_packet, packet)

    def _enqueue_audio_packet(self, packet: bytes) -> None:
        for phone in list(self._phones.values()):
            if not phone.playing:
                continue
            if phone.queue.full():
                try:
                    phone.queue.get_nowait()
                    phone.dropped_frames += 1
                except asyncio.QueueEmpty:
                    pass
            try:
                phone.queue.put_nowait(packet)
            except asyncio.QueueFull:
                phone.dropped_frames += 1

    async def _ws_send_json(self, phone: PhoneClientSession, payload: Dict[str, Any]) -> None:
        async with phone.send_lock:
            await phone.websocket.send_json(payload)

    async def _ws_send_bytes(self, phone: PhoneClientSession, data: bytes) -> None:
        async with phone.send_lock:
            await phone.websocket.send_bytes(data)

    async def _phone_sender_loop(self, phone: PhoneClientSession) -> None:
        try:
            while True:
                data = await phone.queue.get()
                await self._ws_send_bytes(phone, data)
        except asyncio.CancelledError:
            pass
        except Exception:
            pass

    async def _pace_sleep(self, wall_start_s: float, frame_idx: int) -> None:
        target = wall_start_s + frame_idx * 0.020
        rem = target - time.perf_counter()
        if rem > 0.0005:
            await asyncio.sleep(rem)

    async def _emit_local_timeline_burst(self, mono_chirp: np.ndarray) -> float:
        """Feed leading silence + Log-Chirp + trailing silence through MasterTimelineRingBuffer
        at exact 20ms wall-clock pacing so LocalOutputWorker plays through the EXACT live music path."""
        stereo_chirp = np.column_stack((mono_chirp, mono_chirp)).astype(np.float32)
        silence = np.zeros((FRAME_SAMPLES, 2), dtype=np.float32)
        self.timeline.reset()
        self.local_outputs.reset_all_tracking()

        wall_start = time.perf_counter()
        t_cur = wall_start * 1000.0
        frame_idx = 0

        # 22 frames (440ms) leading silence so LocalOutputWorker locks cleanly onto CALIB_SCHEDULE_MS (300ms)
        for _ in range(22):
            self.timeline.write(silence, pts_ms=t_cur)
            t_cur += 20.0
            frame_idx += 1
            await self._pace_sleep(wall_start, frame_idx)

        emit_ms = t_cur
        n = stereo_chirp.shape[0]
        off = 0
        while off < n:
            chunk = stereo_chirp[off : off + FRAME_SAMPLES]
            if chunk.shape[0] < FRAME_SAMPLES:
                pad = np.zeros((FRAME_SAMPLES, 2), dtype=np.float32)
                pad[: chunk.shape[0]] = chunk
                chunk = pad
            self.timeline.write(chunk, pts_ms=t_cur)
            t_cur += 20.0
            off += FRAME_SAMPLES
            frame_idx += 1
            await self._pace_sleep(wall_start, frame_idx)

        # 24 frames (480ms) trailing silence so worker drains chirp completely
        for _ in range(24):
            self.timeline.write(silence, pts_ms=t_cur)
            t_cur += 20.0
            frame_idx += 1
            await self._pace_sleep(wall_start, frame_idx)
        return emit_ms

    async def _emit_phone_timeline_burst(
        self,
        client_id: str,
        mono_chirp: np.ndarray,
        calib_schedule_ms: float,
    ) -> float:
        """Send leading silence + Log-Chirp + trailing silence through the phone's EXACT live
        timestamped playout pipeline at exact 20ms wall-clock pacing (fixes iOS 17 calibration silence)."""
        phone = self._phones.get(client_id)
        if phone is None:
            return time.perf_counter() * 1000.0

        # Drain any stale frames queued before calibration
        while not phone.queue.empty():
            try:
                phone.queue.get_nowait()
            except asyncio.QueueEmpty:
                break

        # Temporarily set fixed calibration delay with zero anchor, unmute/100% gain, and reset timeline
        await self._ws_send_json(
            phone,
            {
                "type": "sync-params",
                "commonTargetMs": calib_schedule_ms,
                "desiredTargetMs": calib_schedule_ms,
                "anchorOffsetMs": 0.0,
                "manualTrimMs": 0.0,
                "calibrating": True,
                "resetTimeline": True,
            },
        )
        await asyncio.sleep(0.06)

        stereo_chirp = np.column_stack((mono_chirp, mono_chirp)).astype(np.float32)
        silence = np.zeros((FRAME_SAMPLES, 2), dtype=np.float32)

        sample_idx = 0
        seq = 1
        wall_start = time.perf_counter()
        t_cur = wall_start * 1000.0
        frame_idx = 0

        # 25 frames (500ms) leading silence at exact 20ms real-time pacing so older iOS (iOS 17)
        # AudioWorklet / FallbackPlayer fills buffer, locks readPos, and fades in BEFORE chirp sample 0!
        for _ in range(25):
            pkt = pack_audio_frame(
                silence,
                seq=seq,
                capture_pts_ms=t_cur,
                sample_index=sample_idx,
                frame_type=FRAME_TYPE_PLAYBACK,
                codec=CODEC_PCM16,
            )
            await self._ws_send_bytes(phone, pkt)
            seq += 1
            sample_idx += FRAME_SAMPLES
            t_cur += 20.0
            frame_idx += 1
            await self._pace_sleep(wall_start, frame_idx)

        emit_ms = t_cur
        n = stereo_chirp.shape[0]
        off = 0
        while off < n:
            chunk = stereo_chirp[off : off + FRAME_SAMPLES]
            if chunk.shape[0] < FRAME_SAMPLES:
                pad = np.zeros((FRAME_SAMPLES, 2), dtype=np.float32)
                pad[: chunk.shape[0]] = chunk
                chunk = pad
            pkt = pack_audio_frame(
                chunk,
                seq=seq,
                capture_pts_ms=t_cur,
                sample_index=sample_idx,
                frame_type=FRAME_TYPE_PLAYBACK,
                codec=CODEC_PCM16,
            )
            await self._ws_send_bytes(phone, pkt)
            seq += 1
            sample_idx += FRAME_SAMPLES
            t_cur += 20.0
            off += FRAME_SAMPLES
            frame_idx += 1
            await self._pace_sleep(wall_start, frame_idx)

        # 25 frames (500ms) trailing silence so chirp plays out cleanly
        for _ in range(25):
            pkt = pack_audio_frame(
                silence,
                seq=seq,
                capture_pts_ms=t_cur,
                sample_index=sample_idx,
                frame_type=FRAME_TYPE_PLAYBACK,
                codec=CODEC_PCM16,
            )
            await self._ws_send_bytes(phone, pkt)
            seq += 1
            sample_idx += FRAME_SAMPLES
            t_cur += 20.0
            frame_idx += 1
            await self._pace_sleep(wall_start, frame_idx)

        return emit_ms

    async def _restore_phone_sync_params(self, client_id: str) -> None:
        phone = self._phones.get(client_id)
        if phone is not None:
            params = self.coordinator.get_phone_sync_params(phone.client_id)
            await self._ws_send_json(
                phone,
                {"type": "sync-params", "calibrating": False, "resetTimeline": True, **params},
            )
            await self._ws_send_json(
                phone,
                {"type": "volume", "volume": phone.volume, "muted": phone.muted},
            )

    async def play_device_test_tone(self, device_id: str) -> Dict[str, Any]:
        """Play a short 350ms pleasant two-tone chime on ONE specific PC speaker or phone."""
        if self.calibrator.is_running:
            return {"ok": False, "message": "声学对齐运行中，请稍候"}

        n_tone = int(SAMPLE_RATE * 0.36)
        t = np.arange(n_tone, dtype=np.float32) / SAMPLE_RATE
        env = np.minimum(1.0, t / 0.012) * np.exp(-t * 5.5)
        tone = (0.55 * (np.sin(2.0 * np.pi * 880.0 * t) + 0.5 * np.sin(2.0 * np.pi * 1320.0 * t)) * env).astype(np.float32)

        if device_id in self._phones:
            phone = self._phones[device_id]
            await self._emit_phone_timeline_burst(device_id, tone, 300.0)
            await self._restore_phone_sync_params(device_id)
            return {"ok": True, "message": f"已向手机「{phone.name}」发送单台试音提示"}

        self.refresh_hardware()
        dev = find_device_by_id_or_name(self._devices_cache["render"], device_id)
        if dev is None or dev.is_virtual_cable:
            return {"ok": False, "message": "未找到该输出设备"}

        prev_mute = self.capture._muted_for_calibration
        self.capture.set_calibration_mute(True)
        await asyncio.sleep(0.03)
        temp_started = False
        try:
            selected_local = self._resolve_selected_local_devices()
            if not self._broadcasting:
                pool = list({d.id: d for d in (selected_local + [dev])}.values())
                self.local_outputs.sync_devices(pool, self.config.local_volumes)
                temp_started = True
                await asyncio.sleep(0.15)
            elif self.local_outputs.get_worker(dev.id) is None:
                self.local_outputs.sync_devices(selected_local + [dev], self.config.local_volumes)
                await asyncio.sleep(0.15)
            self.local_outputs.set_calibration_solo(dev.id, delay_ms=220.0)
            await self._emit_local_timeline_burst(tone)
        finally:
            self.local_outputs.set_calibration_solo(None, delay_ms=None)
            self.timeline.reset()
            self.local_outputs.reset_all_tracking()
            self.capture.set_calibration_mute(prev_mute)
            if temp_started and not self._broadcasting:
                self.local_outputs.stop_all()
        return {"ok": True, "message": f"已向电脑设备「{dev.name}」发送单台试音提示"}

    async def play_verification_clicks(self) -> Dict[str, Any]:
        """Play 3 simultaneous crisp metronome clicks across ALL PC speakers & connected phones
        using the active calibrated T_common & anchor offsets so the user can verify sync by ear."""
        if self.calibrator.is_running:
            return {"ok": False, "message": "请等待当前声学对齐完成"}

        self.refresh_hardware()
        selected_local = self._resolve_selected_local_devices()
        temp_started = False
        if not self._broadcasting and selected_local:
            for dev in selected_local:
                cached = self.config.calibration_cache.get(dev.id)
                trim = self.config.local_trims_ms.get(dev.id, 0.0)
                self.coordinator.register_device(dev.id, dev.name, "local", cached_cal=cached, manual_trim_ms=trim)
            self.local_outputs.sync_devices(selected_local, self.config.local_volumes)
            temp_started = True
            await asyncio.sleep(0.15)

        for phone in list(self._phones.values()):
            await self._restore_phone_sync_params(phone.client_id)

        # Synthesize crisp 12ms 1200Hz woodblock click
        n_click = int(SAMPLE_RATE * 0.012)
        tc = np.arange(n_click, dtype=np.float32) / SAMPLE_RATE
        click = (0.75 * np.sin(2.0 * np.pi * 1200.0 * tc) * np.exp(-tc * 220.0)).astype(np.float32)
        click_frame = np.zeros((FRAME_SAMPLES, 2), dtype=np.float32)
        click_frame[:n_click, 0] = click
        click_frame[:n_click, 1] = click
        silence = np.zeros((FRAME_SAMPLES, 2), dtype=np.float32)

        prev_mute = self.capture._muted_for_calibration
        self.capture.set_calibration_mute(True)
        await asyncio.sleep(0.03)
        try:
            self.timeline.reset()
            self.local_outputs.reset_all_tracking()
            sample_idx = 0
            seq = 1
            wall_start = time.perf_counter()
            t_cur = wall_start * 1000.0
            # Emit 2.4s stream with 3 clicks at frame 25, 55, 85 (every 600ms)
            for idx in range(120):
                frame = click_frame if idx in (25, 55, 85) else silence
                self.timeline.write(frame, pts_ms=t_cur)
                pkt = pack_audio_frame(
                    frame,
                    seq=seq,
                    capture_pts_ms=t_cur,
                    sample_index=sample_idx,
                    frame_type=FRAME_TYPE_PLAYBACK,
                    codec=CODEC_PCM16,
                )
                for phone in list(self._phones.values()):
                    if phone.playing:
                        try:
                            await self._ws_send_bytes(phone, pkt)
                        except Exception:
                            pass
                seq += 1
                sample_idx += FRAME_SAMPLES
                t_cur += 20.0
                await self._pace_sleep(wall_start, idx + 1)
            await asyncio.sleep(0.35)
        finally:
            self.timeline.reset()
            self.local_outputs.reset_all_tracking()
            self.capture.set_calibration_mute(prev_mute)
            if temp_started and not self._broadcasting:
                self.local_outputs.stop_all()

        return {"ok": True, "message": "已播放 3 声全设备同步验证拍（如听起来像单一清脆声响，说明已完全对齐）"}

    async def _request_phone_mic(self, client_id: str, enable: bool) -> bool:
        phone = self._phones.get(client_id)
        if phone is None:
            return False
        if not enable:
            try:
                await phone.websocket.send_json({"type": "mic-control", "enable": False})
            except Exception:
                pass
            return True

        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        phone.mic_ack = fut
        try:
            await phone.websocket.send_json({"type": "mic-control", "enable": True})
            ok = await asyncio.wait_for(fut, timeout=8.0)
            return bool(ok)
        except Exception:
            return False
        finally:
            phone.mic_ack = None

    async def register_phone_client(
        self,
        websocket: WebSocket,
        name: str,
        ip: str,
        client_id: Optional[str] = None,
        mic_capable: bool = False,
        has_worklet: bool = False,
        secure_context: bool = False,
    ) -> PhoneClientSession:
        cid = client_id or f"phone_{secrets.token_hex(4)}"
        # Replace stale connection with same persistent browser client_id
        if cid in self._phones:
            await self.unregister_phone_client(cid)

        alias = self.config.device_aliases.get(cid)
        vol = float(self.config.phone_volumes.get(cid, 1.0))
        muted = bool(self.config.phone_muted.get(cid, False))
        session = PhoneClientSession(
            client_id=cid,
            name=alias or name or "手机浏览器",
            ip=ip,
            websocket=websocket,
            volume=vol,
            muted=muted,
            mic_capable=mic_capable,
            has_worklet=has_worklet,
            secure_context=secure_context,
        )
        session.sender_task = asyncio.create_task(self._phone_sender_loop(session))
        self._phones[cid] = session

        cached = self.config.calibration_cache.get(cid)
        trim = self.config.local_trims_ms.get(cid, 0.0)
        self.coordinator.register_device(cid, session.name, "phone", cached_cal=cached, manual_trim_ms=trim)
        await self._send_phone_sync_update(session)
        await self._ws_send_json(session, {"type": "volume", "volume": session.volume, "muted": session.muted})
        # Update local outputs & OTHER connected phones if active device count changed (new phone gets spatial in welcome)
        sp = self.build_spatial_state()
        self.local_outputs.apply_spatial_configs(
            mode=sp["mode"],
            role_map=sp["roles"],
            has_sub=sp["has_sub"],
            crossover_hz=sp["crossover_hz"],
            satellite_hpf=sp["satellite_hpf"],
        )
        for other_cid, other_phone in list(self._phones.items()):
            if other_cid == cid:
                continue
            try:
                await self._ws_send_json(
                    other_phone,
                    {"type": "spatial-config", **self.get_phone_spatial_payload(other_cid)},
                )
            except Exception:
                pass
        await self._broadcast_dashboard_state()
        return session

    async def unregister_phone_client(self, client_id: str) -> None:
        phone = self._phones.pop(client_id, None)
        if phone and phone.sender_task:
            phone.sender_task.cancel()
        self.coordinator.unregister_device(client_id)
        await self._sync_all_spatial_targets(notify_phones=True)
        await self._broadcast_dashboard_state()

    async def handle_phone_json(self, phone: PhoneClientSession, msg: Dict[str, Any]) -> None:
        mtype = msg.get("type")
        if mtype == "ping":
            t1 = time.perf_counter() * 1000.0
            t2 = time.perf_counter() * 1000.0
            await self._ws_send_json(
                phone,
                {
                    "type": "pong",
                    "t0": msg.get("t0"),
                    "t1": t1,
                    "t2": t2,
                },
            )
        elif mtype == "play-state":
            phone.playing = bool(msg.get("playing", False))
            if msg.get("audioState"):
                phone.audio_state = str(msg["audioState"])
            await self._broadcast_dashboard_state()
        elif mtype == "capabilities":
            phone.mic_capable = bool(msg.get("micCapable", phone.mic_capable))
            phone.has_worklet = bool(msg.get("hasWorklet", phone.has_worklet))
            phone.secure_context = bool(msg.get("secureContext", phone.secure_context))
            await self._broadcast_dashboard_state()
        elif mtype == "telemetry":
            if msg.get("audioState"):
                phone.audio_state = str(msg["audioState"])
            self.coordinator.update_phone_telemetry(
                device_id=phone.client_id,
                live_error_ms=float(msg.get("liveErrorMs", 0.0)),
                rate_ppm=float(msg.get("ratePpm", 0.0)),
                buffer_headroom_ms=float(msg.get("bufferHeadroomMs", 0.0)),
                clock_rtt_ms=float(msg.get("clockRttMs", 0.0)),
                clock_jitter_ms=float(msg.get("clockJitterMs", 0.0)),
                clock_drift_ppm=float(msg.get("clockDriftPpm", 0.0)),
                underrun_count=int(msg.get("underrunCount", 0)),
                resync_count=int(msg.get("resyncCount", 0)),
                route_changed=bool(msg.get("routeChanged", False)),
            )
        elif mtype == "probe-played":
            bid = int(msg.get("burstId", 0))
            elapsed = msg.get("elapsedHostMs")
            fut = phone.probe_acks.get(bid)
            if fut and not fut.done() and elapsed is not None:
                fut.set_result(float(elapsed))
        elif mtype == "mic-status":
            if phone.mic_ack and not phone.mic_ack.done():
                phone.mic_ack.set_result(bool(msg.get("active", False)))
        elif mtype == "set-master-volume":
            vol = msg.get("volume", self.config.master_volume)
            muted = msg.get("muted")
            try:
                await self.set_master_volume(float(vol), None if muted is None else bool(muted))
            except Exception as exc:
                logger.debug("set-master-volume error: %s", exc)
        elif mtype == "media-control":
            action = str(msg.get("action") or "")
            if action in ("play_pause", "next", "prev"):
                await self.control_media(action)

    def handle_phone_binary(self, phone: PhoneClientSession, payload: bytes) -> None:
        """Handle binary phone reference microphone uplink frames: <HI d + int16 mono PCM."""
        if len(payload) < 14:
            return
        magic, sr, est_host_end_ms = struct.unpack_from("<HId", payload, 0)
        if magic != 0x534D:  # "SM" RoomStage Lite Mic
            return
        pcm_bytes = payload[14:]
        # Fallback to host receive clock if client clock isn't ready
        end_ms = est_host_end_ms if est_host_end_ms > 0 else (time.perf_counter() * 1000.0)
        self.calibrator.push_remote_mic_pcm(phone.client_id, pcm_bytes, sr, end_ms)

    async def _send_phone_sync_update(self, phone: PhoneClientSession) -> None:
        params = self.coordinator.get_phone_sync_params(phone.client_id)
        try:
            await self._ws_send_json(phone, {"type": "sync-params", **params})
        except Exception:
            pass

    async def _telemetry_loop(self) -> None:
        tick = 0
        last_resyncs: Dict[str, int] = {}
        while True:
            try:
                await asyncio.sleep(0.5)
                tick += 1
                # Update local outputs telemetry in coordinator
                for lt in self.local_outputs.telemetry():
                    self.coordinator.update_local_telemetry(
                        device_id=lt.device_id,
                        tracking_error_ms=lt.tracking_error_ms,
                        rate_ppm=lt.rate_ppm,
                        underruns=lt.underruns,
                    )
                # Push latest sync params to connected phones (skip while calibrator holds temporary D_calib)
                if not self.calibrator.is_running:
                    for phone in list(self._phones.values()):
                        await self._send_phone_sync_update(phone)
                # Poll Windows Now-Playing GSMTC metadata every 1.5s when any phone or dashboard is open
                if tick % 3 == 0 and (self._phones or self._dashboards):
                    await self.refresh_media_state(force_broadcast=False)
                await self._broadcast_dashboard_state()

                # Persist structured sync telemetry every 5s while broadcasting, or immediately on anomaly
                if self._broadcasting:
                    snap = self.coordinator.snapshot()
                    anomaly = False
                    for d in snap["devices"]:
                        did = d["device_id"]
                        prev_rs = last_resyncs.get(did, 0)
                        if d["resync_count"] > prev_rs:
                            anomaly = True
                            logger.warning(
                                "Sync resync on %s (%s): err=%+.1fms headroom=%.0fms rtt=%.1fms jitter=%.1fms resyncs=%d",
                                d["device_name"], did, d["live_error_ms"], d["buffer_headroom_ms"],
                                d["clock_rtt_ms"], d["clock_jitter_ms"], d["resync_count"],
                            )
                        elif abs(d["live_error_ms"]) > 12.0 and tick % 10 == 0:
                            anomaly = True
                            logger.warning(
                                "High sync drift on %s: err=%+.1fms rate=%+.0fppm headroom=%.0fms rtt=%.1fms drift=%.1fppm",
                                d["device_name"], d["live_error_ms"], d["rate_ppm"],
                                d["buffer_headroom_ms"], d["clock_rtt_ms"], d["clock_drift_ppm"],
                            )
                        last_resyncs[did] = d["resync_count"]
                    if anomaly or (tick % 10 == 0):
                        write_telemetry_record(
                            {
                                "common_target_ms": snap["common_target_ms"],
                                "capture_status": self.capture.status,
                                "timeline_write_pos": self.timeline.write_pos,
                                "devices": [
                                    {
                                        "id": d["device_id"],
                                        "name": d["device_name"],
                                        "type": d["device_type"],
                                        "err_ms": d["live_error_ms"],
                                        "rate_ppm": d["rate_ppm"],
                                        "headroom_ms": d["buffer_headroom_ms"],
                                        "rtt_ms": d["clock_rtt_ms"],
                                        "jitter_ms": d["clock_jitter_ms"],
                                        "drift_ppm": d["clock_drift_ppm"],
                                        "underruns": d["underrun_count"],
                                        "resyncs": d["resync_count"],
                                        "health": d["health"],
                                    }
                                    for d in snap["devices"]
                                ],
                            }
                        )
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Telemetry loop tick error: %s", exc)

    def build_dashboard_state(self) -> Dict[str, Any]:
        return {
            "broadcasting": self._broadcasting,
            "capture_status": self.capture.status,
            "capture_error": self.capture.error,
            "capture_rms": round(self.timeline.rms_level, 4),
            "route_switched": self.route_guard.is_switched,
            "route_message": self._route_message,
            "recovered_notice": self._recovered_device_notice,
            "config": {
                "https_port": self.config.https_port,
                "http_port": self.config.http_port,
                "safety_margin_ms": self.config.safety_margin_ms,
                "codec": self.config.codec,
                "auto_route_vbcable": self.config.auto_route_vbcable,
                "preferred_capture_device": self.config.preferred_capture_device,
                "preferred_mic_device": self.config.preferred_mic_device,
                "selected_lan_ip": self.get_selected_lan_ip(),
                "selected_local_outputs": self.config.selected_local_outputs,
                "local_volumes": self.config.local_volumes,
                "local_muted": self.config.local_muted,
                "phone_volumes": self.config.phone_volumes,
                "phone_muted": self.config.phone_muted,
                "master_volume": self.config.master_volume,
                "master_muted": self.config.master_muted,
                "device_aliases": self.config.device_aliases,
                "local_trims_ms": self.config.local_trims_ms,
                "calibration_cache": self.config.calibration_cache,
            },
            "hardware": self.get_hardware_snapshot(),
            "join": self.get_join_links(),
            "phones": [p.to_summary() for p in self._phones.values()],
            "local_telemetry": [t.__dict__ for t in self.local_outputs.telemetry()],
            "sync": self.coordinator.snapshot(),
            "calibration": self.calibrator.status.to_dict(),
            "media": self._media_state,
            "spatial": self.build_spatial_state(),
        }

    async def _broadcast_dashboard_state(self) -> None:
        if not self._dashboards:
            return
        payload = {"type": "state", "data": self.build_dashboard_state()}
        dead: List[WebSocket] = []
        for ws in list(self._dashboards):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._dashboards.discard(ws)

    def register_dashboard(self, ws: WebSocket) -> None:
        self._dashboards.add(ws)

    def unregister_dashboard(self, ws: WebSocket) -> None:
        self._dashboards.discard(ws)
