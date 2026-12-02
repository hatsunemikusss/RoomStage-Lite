"""Unified-path pre-playback acoustic calibration orchestrator (local PC outputs + LAN phones).

Key Breakthrough (combining VoiceSpreader ESS acoustic truth + DormCast timeline):
Every device — both local PC WASAPI outputs and LAN mobile browsers — plays the Log-Chirp
probe through the EXACT SAME timestamped playout pipeline used for real music at a known
fixed calibration schedule delay (CALIB_SCHEDULE_MS = 200.0 ms, anchor = 0).

Therefore:
  L_meas_local(k) = CALIB_SCHEDULE_MS + L_local_hw(k) + M_mic
  L_meas_phone(i) = CALIB_SCHEDULE_MS + (Δ_hw(i) - δ_asym(i)) + M_mic

Subtracting CALIB_SCHEDULE_MS yields each device's exact excess physical + clock-asymmetry
latency without needing any fragile client ACK packet, and M_mic cancels out 100% identically
across all devices!
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

import numpy as np

from roomstage.acoustic.dsp import (
    BurstEstimate,
    aggregate_bursts,
    gcc_phat_delay_ms,
    generate_log_chirp,
)
from roomstage.acoustic.mic_recorder import LocalMicStream, ReferenceMicStream, RemotePhoneMicStream
from roomstage.audio.devices import AudioEndpointInfo
from roomstage.audio.local_outputs import LocalOutputManager
from roomstage.config import FRAME_SAMPLES, SAMPLE_RATE
from roomstage.sync.coordinator import SyncCoordinator

logger = logging.getLogger(__name__)

# Fixed playout schedule delay used identically by both PC outputs and phones during calibration.
# 300ms gives generous Wi-Fi & older-iOS (e.g. iOS 17) headroom so calibration bursts never drop.
CALIB_SCHEDULE_MS = 300.0
MIN_PHONE_NETWORK_HEADROOM_MS = 80.0


@dataclass
class DeviceCalibrationOutput:
    device_id: str
    device_name: str
    device_type: str  # "local" | "phone"
    detected: bool
    raw_acoustic_ms: float
    measured_latency_ms: float
    anchor_offset_ms: float
    recommended_delay_ms: float
    snr_db: float
    spread_ms: float
    confidence: float
    valid_bursts: int
    total_bursts: int
    correlation_preview: List[float] = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CalibrationStatus:
    running: bool = False
    stage: str = "idle"
    progress: float = 0.0
    current_device: Optional[str] = None
    mic_source: str = ""
    mic_rms: float = 0.0
    message: str = "就绪：点击「一键声学对齐」开始标定全部设备"
    results: List[Dict[str, Any]] = field(default_factory=list)
    common_target_ms: float = 0.0
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


LocalTimelineBurstEmitter = Callable[[np.ndarray], Awaitable[float]]
PhoneTimelineBurstEmitter = Callable[[str, np.ndarray, float], Awaitable[float]]
# LocalTimelineBurstEmitter(mono_chirp) -> emit_host_ms of chirp sample 0
# PhoneTimelineBurstEmitter(client_id, mono_chirp, calib_schedule_ms) -> emit_host_ms of chirp sample 0


class AcousticCalibrator:
    """Orchestrates unified-path sequential acoustic calibration across PC speakers and LAN phones."""

    def __init__(
        self,
        coordinator: SyncCoordinator,
        local_outputs: LocalOutputManager,
        set_capture_mute: Callable[[bool], None],
        emit_local_timeline_burst: LocalTimelineBurstEmitter,
        emit_phone_timeline_burst: PhoneTimelineBurstEmitter,
        restore_phone_sync_params: Callable[[str], Awaitable[None]],
        request_phone_mic: Callable[[str, bool], Awaitable[bool]],
        on_status_update: Callable[[Dict[str, Any]], None],
    ):
        self.coordinator = coordinator
        self.local_outputs = local_outputs
        self._set_capture_mute = set_capture_mute
        self._emit_local_timeline_burst = emit_local_timeline_burst
        self._emit_phone_timeline_burst = emit_phone_timeline_burst
        self._restore_phone_sync_params = restore_phone_sync_params
        self._request_phone_mic = request_phone_mic
        self._on_status_update = on_status_update

        self._status = CalibrationStatus()
        self._task: Optional[asyncio.Task] = None
        self._cancel_event = asyncio.Event()
        self._active_mic: Optional[ReferenceMicStream] = None
        self._remote_mic_stream: Optional[RemotePhoneMicStream] = None
        self._chirp = generate_log_chirp(sample_rate=SAMPLE_RATE, duration_s=0.25, f0=600.0, f1=6000.0, amplitude=0.55)
        self.last_mic_baseline_ms: float = 12.0
        self._results_by_id: Dict[str, Dict[str, Any]] = {}

    @property
    def is_running(self) -> bool:
        return self._status.running

    @property
    def status(self) -> CalibrationStatus:
        if self._active_mic is not None:
            self._status.mic_rms = round(self._active_mic.rms_level, 4)
        return self._status

    def push_remote_mic_pcm(self, client_id: str, pcm_bytes: bytes, sr: int, end_host_ms: float) -> None:
        if self._remote_mic_stream is not None and self._remote_mic_stream.client_id == client_id:
            self._remote_mic_stream.push_pcm16(pcm_bytes, sr, end_host_ms)

    def _emit_status(self) -> None:
        if self._active_mic is not None:
            self._status.mic_rms = round(self._active_mic.rms_level, 4)
        try:
            self._on_status_update(self._status.to_dict())
        except Exception:
            pass

    async def start_calibration(
        self,
        local_devices: List[AudioEndpointInfo],
        phone_devices: List[Tuple[str, str]],
        local_mic: Optional[AudioEndpointInfo] = None,
        remote_mic_client_id: Optional[str] = None,
        bursts_per_device: int = 3,
        preserve_other_results: bool = False,
        existing_mic_baseline_ms: Optional[float] = None,
    ) -> bool:
        if self._status.running:
            return False
        if not local_devices and not phone_devices:
            self._status = CalibrationStatus(
                running=False,
                stage="failed",
                error="请先勾选至少一个电脑输出设备或扫码接入一台手机",
                message="没有可校准的输出设备",
            )
            self._emit_status()
            return False
        if local_mic is None and not remote_mic_client_id:
            self._status = CalibrationStatus(
                running=False,
                stage="failed",
                error="请选择电脑麦克风或指定一台手机作为参考麦克风",
                message="未选择参考麦克风",
            )
            self._emit_status()
            return False

        self._cancel_event.clear()
        self._task = asyncio.create_task(
            self._run_sequence(
                local_devices=local_devices,
                phone_devices=phone_devices,
                local_mic=local_mic,
                remote_mic_client_id=remote_mic_client_id,
                bursts_per_device=max(2, min(5, bursts_per_device)),
                preserve_other_results=preserve_other_results,
                existing_mic_baseline_ms=existing_mic_baseline_ms,
            )
        )
        return True

    async def cancel(self) -> None:
        self._cancel_event.set()
        if self._task and not self._task.done():
            try:
                await asyncio.wait_for(self._task, timeout=3.0)
            except asyncio.TimeoutError:
                self._task.cancel()

    def _merged_results_list(self, current_results: List[DeviceCalibrationOutput]) -> List[Dict[str, Any]]:
        merged = dict(self._results_by_id)
        for r in current_results:
            merged[r.device_id] = r.to_dict()
        return list(merged.values())

    async def _run_sequence(
        self,
        local_devices: List[AudioEndpointInfo],
        phone_devices: List[Tuple[str, str]],
        local_mic: Optional[AudioEndpointInfo],
        remote_mic_client_id: Optional[str],
        bursts_per_device: int,
        preserve_other_results: bool = False,
        existing_mic_baseline_ms: Optional[float] = None,
    ) -> None:
        mic: Optional[ReferenceMicStream] = None
        use_remote_mic = bool(remote_mic_client_id)
        results: List[DeviceCalibrationOutput] = []
        if not preserve_other_results:
            self._results_by_id.clear()

        try:
            self._status = CalibrationStatus(
                running=True,
                stage="preparing",
                progress=0.05,
                mic_source=(f"手机麦克风 ({remote_mic_client_id})" if use_remote_mic else (local_mic.name if local_mic else "")),
                message="正在静音常规播放并初始化统一路径声学标定…",
            )
            self._emit_status()

            self._set_capture_mute(True)
            self.local_outputs.set_calibration_solo(None, delay_ms=CALIB_SCHEDULE_MS)

            if use_remote_mic and remote_mic_client_id:
                mic = RemotePhoneMicStream(remote_mic_client_id)
                self._remote_mic_stream = mic
                mic.start()
                ok = await self._request_phone_mic(remote_mic_client_id, True)
                if not ok:
                    raise RuntimeError("手机麦克风启动失败，请确认手机通过 HTTPS 访问并允许麦克风权限")
            elif local_mic is not None:
                mic = LocalMicStream(local_mic)
                mic.start()

            self._active_mic = mic
            for _ in range(6):
                if self._cancel_event.is_set():
                    raise asyncio.CancelledError()
                await asyncio.sleep(0.1)
                self._emit_status()

            if mic is None or not mic.is_running:
                raise RuntimeError(mic.error if mic and mic.error else "参考麦克风未能启动")

            total_targets = len(local_devices) + len(phone_devices)
            step_idx = 0

            # 1. Calibrate all selected local PC WASAPI outputs via the EXACT live MasterTimelineRingBuffer path
            for dev in local_devices:
                if self._cancel_event.is_set():
                    raise asyncio.CancelledError()
                step_idx += 1
                self._status.stage = "measuring"
                self._status.current_device = dev.name
                self._status.progress = round(0.1 + 0.8 * ((step_idx - 0.5) / max(1, total_targets)), 3)
                self._status.message = f"正在统一路径声学测距 ({step_idx}/{total_targets})：{dev.name}"
                self._emit_status()

                worker = self.local_outputs.get_worker(dev.id)
                if worker is None or not worker.is_running:
                    results.append(
                        DeviceCalibrationOutput(
                            device_id=dev.id,
                            device_name=dev.name,
                            device_type="local",
                            detected=False,
                            raw_acoustic_ms=0.0,
                            measured_latency_ms=0.0,
                            anchor_offset_ms=0.0,
                            recommended_delay_ms=0.0,
                            snr_db=0.0,
                            spread_ms=0.0,
                            confidence=0.0,
                            valid_bursts=0,
                            total_bursts=bursts_per_device,
                            note="该输出设备未启动",
                        )
                    )
                    continue

                self.local_outputs.set_calibration_solo(dev.id, delay_ms=CALIB_SCHEDULE_MS)
                burst_results: List[BurstEstimate] = []
                for _b in range(bursts_per_device):
                    if self._cancel_event.is_set():
                        raise asyncio.CancelledError()
                    emit_ms = await self._emit_local_timeline_burst(self._chirp)
                    # Chirp was emitted at emit_ms, scheduled to play at emit_ms + CALIB_SCHEDULE_MS, duration 250ms
                    await asyncio.sleep(0.55)
                    rec, win_start_ms = mic.extract_window(emit_ms, pre_ms=10.0, duration_ms=1450.0)
                    est = gcc_phat_delay_ms(
                        rec,
                        self._chirp,
                        sample_rate=SAMPLE_RATE,
                        min_delay_ms=max(0.0, CALIB_SCHEDULE_MS - 80.0),
                        max_delay_ms=1150.0,
                    )
                    adjusted_delay = est.delay_ms + (win_start_ms - emit_ms)
                    excess_ms = adjusted_delay - CALIB_SCHEDULE_MS
                    burst_results.append(
                        BurstEstimate(
                            delay_ms=round(excess_ms, 3),
                            snr_db=est.snr_db,
                            peak_ratio=est.peak_ratio,
                            detected=est.detected and (-50.0 <= excess_ms <= 750.0),
                            correlation_preview=est.correlation_preview,
                        )
                    )
                    await asyncio.sleep(0.15)

                agg = aggregate_bursts(burst_results)
                results.append(
                    DeviceCalibrationOutput(
                        device_id=dev.id,
                        device_name=dev.name,
                        device_type="local",
                        detected=agg.detected,
                        raw_acoustic_ms=agg.measured_ms,  # excess = L_local_hw + M_mic
                        measured_latency_ms=agg.measured_ms,
                        anchor_offset_ms=0.0,
                        recommended_delay_ms=0.0,
                        snr_db=agg.snr_db,
                        spread_ms=agg.spread_ms,
                        confidence=agg.confidence,
                        valid_bursts=agg.valid_bursts,
                        total_bursts=agg.total_bursts,
                        correlation_preview=agg.correlation_preview,
                        note="统一路径声学锁定成功" if agg.detected else "未检测到清晰声学峰值，请调大音量或靠近麦克风",
                    )
                )
                self._status.results = [r.to_dict() for r in results]
                self._emit_status()

            # Mute all local outputs while measuring phones
            self.local_outputs.set_calibration_solo(None, delay_ms=CALIB_SCHEDULE_MS)

            # 2. Calibrate all connected LAN phones via the EXACT live timestamped playout pipeline!
            for client_id, client_name in phone_devices:
                if self._cancel_event.is_set():
                    raise asyncio.CancelledError()
                step_idx += 1
                self._status.stage = "measuring"
                self._status.current_device = client_name
                self._status.progress = round(0.1 + 0.8 * ((step_idx - 0.5) / max(1, total_targets)), 3)
                self._status.message = f"正在统一路径声学测距 ({step_idx}/{total_targets})：{client_name}"
                self._emit_status()

                burst_results = []
                for _b in range(bursts_per_device):
                    if self._cancel_event.is_set():
                        raise asyncio.CancelledError()
                    emit_ms = await self._emit_phone_timeline_burst(client_id, self._chirp, CALIB_SCHEDULE_MS)
                    await asyncio.sleep(0.65)
                    rec, win_start_ms = mic.extract_window(emit_ms, pre_ms=10.0, duration_ms=1550.0)
                    est = gcc_phat_delay_ms(
                        rec,
                        self._chirp,
                        sample_rate=SAMPLE_RATE,
                        min_delay_ms=max(0.0, CALIB_SCHEDULE_MS - 140.0),
                        max_delay_ms=1250.0,
                    )
                    adjusted_delay = est.delay_ms + (win_start_ms - emit_ms)
                    # Excess = (Δ_hw - δ_asym) + M_mic — directly cancels ALL unobservable phone latency!
                    excess_ms = adjusted_delay - CALIB_SCHEDULE_MS
                    burst_results.append(
                        BurstEstimate(
                            delay_ms=round(excess_ms, 3),
                            snr_db=est.snr_db,
                            peak_ratio=est.peak_ratio,
                            detected=est.detected and (-120.0 <= excess_ms <= 850.0),
                            correlation_preview=est.correlation_preview,
                        )
                    )
                    await asyncio.sleep(0.15)

                agg = aggregate_bursts(burst_results)
                results.append(
                    DeviceCalibrationOutput(
                        device_id=client_id,
                        device_name=client_name,
                        device_type="phone",
                        detected=agg.detected,
                        raw_acoustic_ms=agg.measured_ms,  # excess = Δ_anchor + M_mic
                        measured_latency_ms=agg.measured_ms,
                        anchor_offset_ms=agg.measured_ms,
                        recommended_delay_ms=0.0,
                        snr_db=agg.snr_db,
                        spread_ms=agg.spread_ms,
                        confidence=agg.confidence,
                        valid_bursts=agg.valid_bursts,
                        total_bursts=agg.total_bursts,
                        correlation_preview=agg.correlation_preview,
                        note=(
                            f"已锚定真实端到端偏差 Δ={agg.measured_ms:+.1f}ms"
                            if agg.detected
                            else "未检测到手机脉冲音，请确认手机已点击「开始收听」且未静音"
                        ),
                    )
                )
                self._status.results = [r.to_dict() for r in results]
                self._emit_status()

            # 3. Subtract shared mic input latency equally from ALL devices so relative error == 0.00ms!
            detected_list = [r for r in results if r.detected]
            if detected_list:
                # When calibrating a single device, reuse the saved mic_baseline_ms so it stays
                # 100% aligned with previously calibrated devices!
                if preserve_other_results and existing_mic_baseline_ms is not None:
                    mic_baseline = float(max(0.0, existing_mic_baseline_ms))
                else:
                    min_excess = min(r.raw_acoustic_ms for r in detected_list)
                    mic_baseline = min(max(0.0, mic.input_latency_hint_ms), max(0.0, min_excess - 10.0))
                self.last_mic_baseline_ms = round(mic_baseline, 2)

                for r in detected_list:
                    clean_excess = round(r.raw_acoustic_ms - mic_baseline, 2)
                    if r.device_type == "local":
                        r.measured_latency_ms = max(5.0, clean_excess)
                        r.anchor_offset_ms = 0.0
                    else:
                        # Phone's true acoustic anchor offset (Δ_hw - δ_asym)
                        r.anchor_offset_ms = clean_excess
                        # Phone needs T_common >= anchor_offset + MIN_PHONE_NETWORK_HEADROOM_MS so its
                        # AudioWorklet always holds >= 80ms of anti-jitter buffer headroom!
                        r.measured_latency_ms = round(max(40.0, clean_excess + MIN_PHONE_NETWORK_HEADROOM_MS), 2)
                        r.note = f"已锚定真实声学硬件偏差 Δ={r.anchor_offset_ms:+.1f}ms（含蓝牙/DAC/时钟不对称）"

                for r in detected_list:
                    self.coordinator.apply_acoustic_calibration(
                        device_id=r.device_id,
                        device_name=r.device_name,
                        device_type=r.device_type,
                        measured_acoustic_ms=r.measured_latency_ms,
                        anchor_offset_ms=r.anchor_offset_ms,
                        snr_db=r.snr_db,
                        spread_ms=r.spread_ms,
                        confidence=r.confidence,
                    )

                common_target = self.coordinator.recompute_common_target(force_immediate=True)
                for r in detected_list:
                    if r.device_type == "local":
                        r.recommended_delay_ms = round(max(0.0, common_target - r.measured_latency_ms), 2)
                    else:
                        r.recommended_delay_ms = round(max(0.0, common_target - r.anchor_offset_ms), 2)

                for r in results:
                    self._results_by_id[r.device_id] = r.to_dict()

                scope_label = f"「{results[0].device_name}」单独" if (preserve_other_results and len(results) == 1) else "全设备"
                self._status = CalibrationStatus(
                    running=False,
                    stage="completed",
                    progress=1.0,
                    mic_source=self._status.mic_source,
                    message=f"{scope_label}声学对齐完成！共同目标延迟 {common_target:.0f} ms（本次标定 {len(detected_list)}/{len(results)} 台）",
                    results=self._merged_results_list(results),
                    common_target_ms=round(common_target, 1),
                )
            else:
                for r in results:
                    self._results_by_id[r.device_id] = r.to_dict()
                self._status = CalibrationStatus(
                    running=False,
                    stage="failed",
                    progress=1.0,
                    mic_source=self._status.mic_source,
                    error="未检测到清晰声学脉冲，请提高扬声器/手机音量、确认手机已点「开始收听」后重试",
                    message="声学标定未检测到有效信号",
                    results=self._merged_results_list(results),
                )
            self._emit_status()

        except asyncio.CancelledError:
            self._status = CalibrationStatus(
                running=False,
                stage="cancelled",
                progress=0.0,
                message="声学对齐已取消",
                results=[r.to_dict() for r in results],
            )
            self._emit_status()
        except Exception as exc:
            logger.exception("Acoustic calibration failed")
            self._status = CalibrationStatus(
                running=False,
                stage="failed",
                progress=0.0,
                error=str(exc),
                message=f"声学对齐失败：{exc}",
                results=[r.to_dict() for r in results],
            )
            self._emit_status()
        finally:
            if use_remote_mic and remote_mic_client_id:
                try:
                    await self._request_phone_mic(remote_mic_client_id, False)
                except Exception:
                    pass
            if mic is not None:
                mic.stop()
            self._active_mic = None
            self._remote_mic_stream = None
            self.local_outputs.set_calibration_solo(None, delay_ms=None)
            self.local_outputs.timeline.reset()
            self.local_outputs.reset_all_tracking()
            for cid, _ in phone_devices:
                try:
                    await self._restore_phone_sync_params(cid)
                except Exception:
                    pass
            self._set_capture_mute(False)
