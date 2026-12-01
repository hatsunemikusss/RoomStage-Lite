"""Unified multi-device SyncCoordinator combining Stage-1 Acoustic Anchors & Stage-2 Real-Time Network Verification."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Any, Deque, Dict, List, Optional


@dataclass
class DeviceSyncState:
    device_id: str
    device_name: str
    device_type: str  # "local" | "phone"
    connected: bool = True
    calibrated: bool = False

    # Stage 1: Acoustic Calibration Ground Truth
    measured_acoustic_ms: float = 40.0
    anchor_offset_ms: float = 0.0
    manual_trim_ms: float = 0.0
    snr_db: float = 0.0
    spread_ms: float = 0.0
    confidence: float = 0.0
    calibrated_at_epoch: float = 0.0

    # Stage 2: Live Real-Time Network & Drift Verification
    live_error_ms: float = 0.0
    rate_ppm: float = 0.0
    buffer_headroom_ms: float = 0.0
    clock_rtt_ms: float = 0.0
    clock_jitter_ms: float = 0.0
    clock_drift_ppm: float = 0.0
    underrun_count: int = 0
    resync_count: int = 0
    route_changed_warning: bool = False
    recalibrate_recommended: bool = False
    health: str = "等待标定"  # "已锁定" | "微调追踪" | "抖动吸收" | "建议重校" | "等待标定"
    last_seen_ms: float = 0.0
    error_history: Deque[float] = field(default_factory=lambda: deque(maxlen=40))

    def effective_latency_ms(self) -> float:
        return max(5.0, self.measured_acoustic_ms)

    def to_dict(self, common_target_ms: float) -> Dict[str, Any]:
        return {
            "device_id": self.device_id,
            "device_name": self.device_name,
            "device_type": self.device_type,
            "connected": self.connected,
            "calibrated": self.calibrated,
            "measured_acoustic_ms": round(self.measured_acoustic_ms, 2),
            "anchor_offset_ms": round(self.anchor_offset_ms, 2),
            "manual_trim_ms": round(self.manual_trim_ms, 2),
            "target_compensation_ms": round(max(0.0, common_target_ms - self.measured_acoustic_ms + self.manual_trim_ms), 2),
            "snr_db": round(self.snr_db, 1),
            "spread_ms": round(self.spread_ms, 2),
            "confidence": round(self.confidence, 2),
            "live_error_ms": round(self.live_error_ms, 2),
            "rate_ppm": round(self.rate_ppm, 1),
            "buffer_headroom_ms": round(self.buffer_headroom_ms, 1),
            "clock_rtt_ms": round(self.clock_rtt_ms, 1),
            "clock_jitter_ms": round(self.clock_jitter_ms, 1),
            "clock_drift_ppm": round(self.clock_drift_ppm, 1),
            "underrun_count": self.underrun_count,
            "resync_count": self.resync_count,
            "route_changed_warning": self.route_changed_warning,
            "recalibrate_recommended": self.recalibrate_recommended,
            "health": self.health,
            "error_history": [round(x, 2) for x in self.error_history],
        }


class SyncCoordinator:
    """Manages unified common playout target across PC local outputs and LAN phones."""

    def __init__(
        self,
        safety_margin_ms: float = 60.0,
        min_target_ms: float = 120.0,
        max_target_ms: float = 2000.0,
    ):
        self.safety_margin_ms = float(safety_margin_ms)
        self.min_target_ms = float(min_target_ms)
        self.max_target_ms = float(max_target_ms)
        self._lock = threading.RLock()
        self._devices: Dict[str, DeviceSyncState] = {}
        self._desired_target_ms: float = max(min_target_ms, 180.0)
        self._active_target_ms: float = self._desired_target_ms
        self._last_advance_ms: float = time.perf_counter() * 1000.0
        self._low_headroom_since: Dict[str, float] = {}
        self._high_error_since: Dict[str, float] = {}
        self._stable_since: Dict[str, float] = {}

    @property
    def common_target_ms(self) -> float:
        with self._lock:
            self._advance_target_locked()
            return self._active_target_ms

    @property
    def desired_target_ms(self) -> float:
        with self._lock:
            return self._desired_target_ms

    def set_safety_margin(self, margin_ms: float) -> float:
        with self._lock:
            self.safety_margin_ms = float(max(20.0, min(300.0, margin_ms)))
            return self.recompute_common_target(force_immediate=False)

    def register_device(
        self,
        device_id: str,
        device_name: str,
        device_type: str,
        cached_cal: Optional[Dict[str, Any]] = None,
        manual_trim_ms: float = 0.0,
    ) -> DeviceSyncState:
        with self._lock:
            now_ms = time.perf_counter() * 1000.0
            st = self._devices.get(device_id)
            if st is None:
                default_lat = 30.0 if device_type == "local" else 110.0
                st = DeviceSyncState(
                    device_id=device_id,
                    device_name=device_name,
                    device_type=device_type,
                    measured_acoustic_ms=default_lat,
                    manual_trim_ms=manual_trim_ms,
                    last_seen_ms=now_ms,
                )
                if cached_cal:
                    st.calibrated = True
                    st.measured_acoustic_ms = float(cached_cal.get("measured_acoustic_ms", default_lat))
                    st.anchor_offset_ms = float(cached_cal.get("anchor_offset_ms", 0.0))
                    st.manual_trim_ms = float(cached_cal.get("manual_trim_ms", manual_trim_ms))
                    st.snr_db = float(cached_cal.get("snr_db", 0.0))
                    st.spread_ms = float(cached_cal.get("spread_ms", 0.0))
                    st.confidence = float(cached_cal.get("confidence", 0.0))
                    st.calibrated_at_epoch = float(cached_cal.get("calibrated_at_epoch", 0.0))
                    st.health = "已加载上次标定"
                self._devices[device_id] = st
            else:
                st.device_name = device_name
                st.connected = True
                st.last_seen_ms = now_ms
            self.recompute_common_target(force_immediate=False)
            return st

    def unregister_device(self, device_id: str) -> None:
        with self._lock:
            self._devices.pop(device_id, None)
            self._low_headroom_since.pop(device_id, None)
            self._high_error_since.pop(device_id, None)
            self._stable_since.pop(device_id, None)
            self.recompute_common_target(force_immediate=False)

    def apply_acoustic_calibration(
        self,
        device_id: str,
        device_name: str,
        device_type: str,
        measured_acoustic_ms: float,
        anchor_offset_ms: float,
        snr_db: float,
        spread_ms: float,
        confidence: float,
    ) -> DeviceSyncState:
        with self._lock:
            st = self.register_device(device_id, device_name, device_type)
            st.calibrated = True
            st.measured_acoustic_ms = float(max(5.0, measured_acoustic_ms))
            st.anchor_offset_ms = float(anchor_offset_ms)
            st.snr_db = float(snr_db)
            st.spread_ms = float(spread_ms)
            st.confidence = float(confidence)
            st.calibrated_at_epoch = time.time()
            st.route_changed_warning = False
            st.recalibrate_recommended = False
            st.health = "声学已锁定"
            self._high_error_since.pop(device_id, None)
            self._low_headroom_since.pop(device_id, None)
            return st

    def set_manual_trim(self, device_id: str, trim_ms: float) -> Optional[DeviceSyncState]:
        with self._lock:
            st = self._devices.get(device_id)
            if st is None:
                return None
            st.manual_trim_ms = float(max(-150.0, min(150.0, trim_ms)))
            return st

    def get_local_target_delay_ms(self, device_id: str) -> float:
        """Exact ring-buffer read delay for a local PC output device."""
        with self._lock:
            self._advance_target_locked()
            st = self._devices.get(device_id)
            if st is None:
                return self._active_target_ms
            # Positive manual_trim_ms delays this device slightly more
            return max(0.0, self._active_target_ms - st.measured_acoustic_ms + st.manual_trim_ms)

    def get_phone_sync_params(self, device_id: str) -> Dict[str, float]:
        """Return playout target and calibrated anchor for a remote phone AudioWorklet."""
        with self._lock:
            self._advance_target_locked()
            st = self._devices.get(device_id)
            anchor = st.anchor_offset_ms if st else 0.0
            trim = st.manual_trim_ms if st else 0.0
            return {
                "commonTargetMs": round(self._active_target_ms, 2),
                "desiredTargetMs": round(self._desired_target_ms, 2),
                "anchorOffsetMs": round(anchor, 2),
                "manualTrimMs": round(trim, 2),
            }

    def update_local_telemetry(
        self,
        device_id: str,
        tracking_error_ms: float,
        rate_ppm: float,
        underruns: int,
    ) -> None:
        with self._lock:
            st = self._devices.get(device_id)
            if st is None:
                return
            st.live_error_ms = float(tracking_error_ms)
            st.rate_ppm = float(rate_ppm)
            st.underrun_count = int(underruns)
            st.last_seen_ms = time.perf_counter() * 1000.0
            st.error_history.append(st.live_error_ms)
            if abs(st.live_error_ms) <= 2.5:
                st.health = "已锁定" if st.calibrated else "追踪中 (未标定)"
            elif abs(st.live_error_ms) <= 15.0:
                st.health = "微调追踪"
            else:
                st.health = "重锁中"

    def update_phone_telemetry(
        self,
        device_id: str,
        live_error_ms: float,
        rate_ppm: float,
        buffer_headroom_ms: float,
        clock_rtt_ms: float,
        clock_jitter_ms: float,
        clock_drift_ppm: float,
        underrun_count: int,
        resync_count: int,
        route_changed: bool = False,
    ) -> None:
        with self._lock:
            st = self._devices.get(device_id)
            if st is None:
                return
            now_ms = time.perf_counter() * 1000.0
            st.live_error_ms = float(live_error_ms)
            st.rate_ppm = float(rate_ppm)
            st.buffer_headroom_ms = float(buffer_headroom_ms)
            st.clock_rtt_ms = float(clock_rtt_ms)
            st.clock_jitter_ms = float(clock_jitter_ms)
            st.clock_drift_ppm = float(clock_drift_ppm)
            st.underrun_count = int(underrun_count)
            st.resync_count = int(resync_count)
            st.last_seen_ms = now_ms
            st.error_history.append(st.live_error_ms)

            if route_changed:
                st.route_changed_warning = True
                st.recalibrate_recommended = True

            # Real-time network verification: adaptively bump T_common ONLY when sustained headroom shortage occurs
            if buffer_headroom_ms < 20.0:
                since = self._low_headroom_since.setdefault(device_id, now_ms)
                if now_ms - since >= 3000.0:
                    needed = self._desired_target_ms + 30.0
                    self._desired_target_ms = min(self.max_target_ms, needed)
                    self._low_headroom_since[device_id] = now_ms
            else:
                self._low_headroom_since.pop(device_id, None)

            # Flag recalibration recommendation if sustained tracking error stays high,
            # and auto-clear transient drift warnings once locked stably <= 5ms for 5s.
            if abs(live_error_ms) > 20.0:
                self._stable_since.pop(device_id, None)
                since_e = self._high_error_since.setdefault(device_id, now_ms)
                if now_ms - since_e >= 6000.0:
                    st.recalibrate_recommended = True
            else:
                self._high_error_since.pop(device_id, None)
                if st.recalibrate_recommended and not st.route_changed_warning and abs(live_error_ms) <= 5.0:
                    since_ok = self._stable_since.setdefault(device_id, now_ms)
                    if now_ms - since_ok >= 5000.0:
                        st.recalibrate_recommended = False
                        self._stable_since.pop(device_id, None)
                else:
                    self._stable_since.pop(device_id, None)

            if st.route_changed_warning:
                st.health = "音频路由变化 · 建议重校"
            elif st.recalibrate_recommended:
                st.health = "偏差偏大 · 建议重校"
            elif clock_jitter_ms > 25.0:
                st.health = "抖动吸收中"
            elif abs(st.live_error_ms) <= 3.0:
                st.health = "已锁定" if st.calibrated else "网络追踪 (未声学标定)"
            else:
                st.health = "微调追踪"

    def recompute_common_target(self, force_immediate: bool = False) -> float:
        with self._lock:
            active = [d for d in self._devices.values() if d.connected]
            if not active:
                goal = self.min_target_ms
            else:
                slowest = max(d.effective_latency_ms() for d in active)
                # Ensure phones always have enough network headroom beyond their acoustic baseline
                goal = slowest + self.safety_margin_ms
                goal = max(self.min_target_ms, min(self.max_target_ms, goal))

            self._desired_target_ms = round(goal, 1)
            if force_immediate:
                self._active_target_ms = self._desired_target_ms
                self._last_advance_ms = time.perf_counter() * 1000.0
            else:
                self._advance_target_locked()
            return self._active_target_ms

    def _advance_target_locked(self) -> None:
        now_ms = time.perf_counter() * 1000.0
        dt_s = max(0.0, min(2.0, (now_ms - self._last_advance_ms) / 1000.0))
        self._last_advance_ms = now_ms
        diff = self._desired_target_ms - self._active_target_ms
        if abs(diff) <= 0.2:
            self._active_target_ms = self._desired_target_ms
            return
        # Smooth ramp at max 20ms/sec so micro-resamplers absorb changes inaudibly
        max_step = 20.0 * dt_s
        if diff > 0:
            self._active_target_ms += min(diff, max_step)
        else:
            self._active_target_ms -= min(-diff, max_step)

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            self._advance_target_locked()
            return {
                "common_target_ms": round(self._active_target_ms, 1),
                "desired_target_ms": round(self._desired_target_ms, 1),
                "safety_margin_ms": round(self.safety_margin_ms, 1),
                "devices": [d.to_dict(self._active_target_ms) for d in self._devices.values()],
            }

    def export_calibration_cache(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            cache: Dict[str, Dict[str, Any]] = {}
            for d in self._devices.values():
                if d.calibrated:
                    cache[d.device_id] = {
                        "device_id": d.device_id,
                        "device_name": d.device_name,
                        "device_type": d.device_type,
                        "measured_acoustic_ms": round(d.measured_acoustic_ms, 2),
                        "anchor_offset_ms": round(d.anchor_offset_ms, 2),
                        "manual_trim_ms": round(d.manual_trim_ms, 2),
                        "snr_db": round(d.snr_db, 2),
                        "spread_ms": round(d.spread_ms, 2),
                        "confidence": round(d.confidence, 3),
                        "calibrated_at_epoch": d.calibrated_at_epoch,
                    }
            return cache
