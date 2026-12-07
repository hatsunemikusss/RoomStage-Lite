"""Multi-output Windows WASAPI playback engine with per-device delay & crystal drift lock.

Uses the exact same MasterTimelineRingBuffer + host_ms_to_sample_pos() scheduling equation
for BOTH pre-playback acoustic calibration and live music playback, guaranteeing 0.0ms
systematic offset between calibration and playback.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

import numpy as np

from roomstage.audio.devices import AudioEndpointInfo
from roomstage.audio.pa_host import pa_host
from roomstage.audio.rt_priority import register_mmcss_pro_audio, revert_mmcss_pro_audio
from roomstage.audio.spatial_dsp import SpatialChannelProcessor
from roomstage.audio.timeline import MasterTimelineRingBuffer
from roomstage.config import CHANNELS, SAMPLE_RATE

try:
    import pyaudiowpatch as pyaudio
except ImportError:  # pragma: no cover
    pyaudio = None

logger = logging.getLogger(__name__)


def soft_limit_stereo(audio: np.ndarray, knee: float = 0.88, ceiling: float = 0.96) -> np.ndarray:
    """Zero-latency C2-smooth soft-knee peak limiter preventing digital/WASAPI bass clipping.

    - Strictly bit-transparent (unity gain, 0% THD) for all samples with |x| <= knee (-1.11 dBFS).
    - Smoothly compresses peaks above `knee` asymptotically toward `ceiling` (-0.35 dBFS),
      preventing harsh square-wave clipping and Windows WASAPI CAudioLimiter / Realtek APO distortion.
    """
    if audio.size == 0:
        return audio
    peak = float(np.max(np.abs(audio)))
    if not np.isfinite(peak):
        audio = np.nan_to_num(audio, nan=0.0, posinf=ceiling, neginf=-ceiling)
        peak = float(np.max(np.abs(audio)))
    if peak <= knee:
        return audio
    headroom = max(1e-4, float(ceiling - knee))
    mag = np.abs(audio)
    over = mag > knee
    out = audio.copy()
    excess = (mag[over] - knee) / headroom
    limited = knee + headroom * np.tanh(excess)
    out[over] = np.copysign(limited, audio[over]).astype(np.float32, copy=False)
    return out


@dataclass
class LocalOutputTelemetry:
    device_id: str
    device_name: str
    active: bool
    target_delay_ms: float
    tracking_error_ms: float
    rate_ppm: float
    volume: float
    muted: bool
    underruns: int
    status: str


class LocalOutputWorker:
    """Drives a single Windows WASAPI render endpoint via hardware-clocked PortAudio callback."""

    def __init__(
        self,
        device: AudioEndpointInfo,
        timeline: MasterTimelineRingBuffer,
        get_target_delay_ms: Callable[[str], float],
        volume: float = 1.0,
        muted: bool = False,
        master_volume: float = 1.0,
        master_muted: bool = False,
        loudness_db: float = 0.0,
    ):
        self.device = device
        self.timeline = timeline
        self._get_target_delay_ms = get_target_delay_ms
        self.volume = float(np.clip(volume, 0.0, 1.5))
        self.muted = bool(muted)
        self.master_volume = float(np.clip(master_volume, 0.0, 1.5))
        self.master_muted = bool(master_muted)
        self.loudness_db = float(np.clip(loudness_db, -12.0, 6.0))

        self._stop_event = threading.Event()
        self._stream = None
        self._out_sr: int = SAMPLE_RATE
        self._out_ch: int = CHANNELS
        self._running = False
        self._status = "就绪"

        # PI drift-tracking state
        self._read_pos: Optional[float] = None
        self._integral_err_ms: float = 0.0
        self._filtered_err_ms: float = 0.0
        self._large_err_streak: int = 0
        self._last_error_ms: float = 0.0
        self._last_rate: float = 1.0
        self._last_target_delay_ms: float = 0.0
        self._last_eff_gain: Optional[float] = None
        self._underruns: int = 0
        self._hw_underflows: int = 0
        self._mmcss_handle: Optional[int] = None
        self._mmcss_tid: int = 0

        # Unified-path calibration override: plays through the EXACT SAME timeline path,
        # optionally muting non-target outputs or overriding target_delay_ms = D_calib.
        self._override_muted: bool = False
        self._override_delay_ms: Optional[float] = None
        self._spatial = SpatialChannelProcessor(sample_rate=SAMPLE_RATE)

    @property
    def is_running(self) -> bool:
        return self._running

    def set_volume(self, volume: float, muted: Optional[bool] = None) -> None:
        self.volume = float(np.clip(volume, 0.0, 1.5))
        if muted is not None:
            self.muted = bool(muted)

    def set_master_volume(self, volume: float, muted: Optional[bool] = None) -> None:
        self.master_volume = float(np.clip(volume, 0.0, 1.5))
        if muted is not None:
            self.master_muted = bool(muted)

    def set_loudness_db(self, db: float) -> None:
        self.loudness_db = float(np.clip(db, -12.0, 6.0))

    def set_spatial_config(
        self,
        *,
        mode: str,
        role: str,
        has_sub: bool,
        crossover_hz: float,
        satellite_hpf: bool,
    ) -> None:
        self._spatial.configure(
            mode=mode,
            role=role,
            has_sub=has_sub,
            crossover_hz=crossover_hz,
            satellite_hpf=satellite_hpf,
            sample_rate=self._out_sr,
        )

    def set_calibration_override(self, muted: bool, delay_ms: Optional[float]) -> None:
        self._override_muted = bool(muted)
        self._override_delay_ms = delay_ms
        self._read_pos = None
        self._integral_err_ms = 0.0
        self._filtered_err_ms = 0.0
        self._large_err_streak = 0
        self._last_rate = 1.0
        self._last_eff_gain = None

    def reset_tracking(self) -> None:
        self._read_pos = None
        self._integral_err_ms = 0.0
        self._filtered_err_ms = 0.0
        self._large_err_streak = 0
        self._last_rate = 1.0
        self._last_eff_gain = None

    def get_telemetry(self) -> LocalOutputTelemetry:
        return LocalOutputTelemetry(
            device_id=self.device.id,
            device_name=self.device.name,
            active=self._running,
            target_delay_ms=round(self._last_target_delay_ms, 2),
            tracking_error_ms=round(self._last_error_ms, 2),
            rate_ppm=round((self._last_rate - 1.0) * 1e6, 1),
            volume=round(self.volume, 2),
            muted=self.muted,
            underruns=self._underruns + self._hw_underflows,
            status=self._status,
        )

    def start(self) -> None:
        self.stop()
        if pyaudio is None:
            self._status = "PyAudioWPatch 不可用"
            return

        self._stop_event.clear()
        self._read_pos = None
        self._integral_err_ms = 0.0
        self._filtered_err_ms = 0.0
        self._large_err_streak = 0
        self._last_rate = 1.0
        self._last_eff_gain = None
        self._underruns = 0
        self._hw_underflows = 0
        self._mmcss_handle = None
        self._mmcss_tid = 0
        try:
            dev_info = pa_host.run_locked(lambda pa: pa.get_device_info_by_index(self.device.index))
            self._out_sr = int(round(float(dev_info["defaultSampleRate"])))
            self._out_ch = max(1, min(2, int(dev_info["maxOutputChannels"])))
            self._spatial.configure(
                mode=self._spatial._mode,
                role=self._spatial._role,
                has_sub=self._spatial._has_sub,
                crossover_hz=self._spatial._crossover_hz,
                satellite_hpf=self._spatial._satellite_hpf,
                sample_rate=self._out_sr,
            )
            hw_chunk = max(128, int(round(self._out_sr * 0.01)))

            self._stream = pa_host.open_stream(
                format=pyaudio.paFloat32,
                channels=self._out_ch,
                rate=self._out_sr,
                output=True,
                output_device_index=self.device.index,
                frames_per_buffer=hw_chunk,
                stream_callback=self._pa_callback,
                start=False,
            )
            self._running = True
            self._status = f"运行中 ({self._out_sr}Hz)"
            pa_host.start_stream(self._stream)
            logger.info("Local output started: [%d] %s @ %dHz", self.device.index, self.device.name, self._out_sr)
        except Exception as exc:
            self._status = f"输出异常: {exc}"
            self._running = False
            pa_host.close_stream(self._stream)
            self._stream = None
            logger.exception("LocalOutputWorker failed to start for %s", self.device.name)

    def stop(self) -> None:
        self._stop_event.set()
        if self._stream is not None:
            pa_host.close_stream(self._stream)
            self._stream = None
        self._running = False
        self._status = "已停止"

    def _pa_callback(self, in_data, frame_count, time_info, status_flags):
        tid = threading.get_ident()
        if tid != self._mmcss_tid:
            self._mmcss_tid = tid
            self._mmcss_handle = register_mmcss_pro_audio()

        if self._stop_event.is_set():
            if self._mmcss_handle is not None:
                revert_mmcss_pro_audio(self._mmcss_handle)
                self._mmcss_handle = None
            zeros = np.zeros((frame_count, self._out_ch), dtype=np.float32)
            return (zeros.tobytes(), pyaudio.paComplete)

        if pyaudio is not None and (status_flags & getattr(pyaudio, "paOutputUnderflow", 0)):
            self._hw_underflows += 1

        try:
            out_block = self._render_timeline_block(frame_count)
            if self._out_ch == 1:
                out_block = np.mean(out_block, axis=1, keepdims=True).astype(np.float32)
            return (np.ascontiguousarray(out_block, dtype=np.float32).tobytes(), pyaudio.paContinue)
        except Exception as exc:
            logger.debug("Output callback error on %s: %s", self.device.name, exc)
            zeros = np.zeros((frame_count, self._out_ch), dtype=np.float32)
            return (zeros.tobytes(), pyaudio.paContinue)

    def _render_timeline_block(self, n_out_frames: int) -> np.ndarray:
        now_ms = time.perf_counter() * 1000.0
        target_delay_ms = (
            float(self._override_delay_ms)
            if self._override_delay_ms is not None
            else max(0.0, float(self._get_target_delay_ms(self.device.id)))
        )
        self._last_target_delay_ms = target_delay_ms

        target_pos = self.timeline.host_ms_to_sample_pos(now_ms - target_delay_ms)
        if target_pos is None or target_pos < 0:
            self._last_error_ms = 0.0
            return np.zeros((n_out_frames, CHANNELS), dtype=np.float32)

        wpos = self.timeline.write_pos
        nominal_step = SAMPLE_RATE / float(self._out_sr)
        needed = n_out_frames * nominal_step + 4.0

        if self._read_pos is None:
            # Wait until timeline actually contains target_pos + 1 block to prevent startup underruns
            if wpos < target_pos + needed:
                return np.zeros((n_out_frames, CHANNELS), dtype=np.float32)
            self._read_pos = target_pos
            self._integral_err_ms = 0.0
            self._filtered_err_ms = 0.0
            self._large_err_streak = 0
            self._last_rate = 1.0

        err_samples = target_pos - self._read_pos
        err_ms = err_samples / (SAMPLE_RATE / 1000.0)
        self._last_error_ms = err_ms

        if abs(err_ms) > 40.0:
            self._large_err_streak += 1
        else:
            self._large_err_streak = 0

        if abs(err_ms) > 65.0 or (abs(err_ms) > 40.0 and self._large_err_streak >= 3):
            if wpos >= target_pos + needed:
                old_audio, _, _ = self.timeline.read_resampled(self._read_pos, n_out_frames, nominal_step)
                self._read_pos = target_pos
                self._integral_err_ms = 0.0
                self._filtered_err_ms = 0.0
                self._large_err_streak = 0
                rate = 1.0
                new_audio, next_pos, underrun = self.timeline.read_resampled(self._read_pos, n_out_frames, nominal_step)
                # Clickless raised-cosine crossfade from old cursor to new cursor (never drops to 0.0 mid-wave)
                p = np.linspace(0.0, np.pi, n_out_frames, dtype=np.float32)
                fade = (0.5 - 0.5 * np.cos(p))[:, None]
                audio = old_audio * (1.0 - fade) + new_audio * fade
            else:
                return np.zeros((n_out_frames, CHANNELS), dtype=np.float32)
        else:
            dt_sec = n_out_frames / float(self._out_sr)
            # Smooth instantaneous WASAPI callback burst jitter before feeding the PI loop
            self._filtered_err_ms = 0.80 * self._filtered_err_ms + 0.20 * err_ms
            ctrl_err = self._filtered_err_ms
            if abs(ctrl_err) <= 0.8:
                self._integral_err_ms *= 0.99
                target_rate = 1.0 + float(np.clip(self._integral_err_ms * 1e-5, -0.002, 0.002))
            else:
                self._integral_err_ms = float(np.clip(self._integral_err_ms + ctrl_err * dt_sec, -40.0, 40.0))
                corr = ctrl_err * 0.00028 + self._integral_err_ms * 0.00005
                target_rate = float(np.clip(1.0 + corr, 0.995, 1.005))
            # Slew-limit rate changes (max ±500 ppm per block) to eliminate low-frequency FM warble
            max_step = 0.0005
            rate = float(np.clip(target_rate, self._last_rate - max_step, self._last_rate + max_step))
            audio, next_pos, underrun = self.timeline.read_resampled(self._read_pos, n_out_frames, nominal_step * rate)

        self._read_pos = next_pos
        self._last_rate = rate
        if underrun:
            self._underruns += 1

        if self._override_muted:
            self._last_eff_gain = 0.0
            return np.zeros((n_out_frames, CHANNELS), dtype=np.float32)
        if self._override_delay_ms is not None:
            # Play calibration probe / solo test tone full-range at calibrated gain (bypass spatial DSP)
            return audio
        if self.muted or self.master_muted:
            self._last_eff_gain = 0.0
            return np.zeros((n_out_frames, CHANNELS), dtype=np.float32)
        audio = self._spatial.process(audio)
        trim_lin = 10.0 ** (self.loudness_db / 20.0)
        eff_gain = self.volume * self.master_volume * trim_lin
        if eff_gain <= 0.001 and (self._last_eff_gain is None or self._last_eff_gain <= 0.001):
            self._last_eff_gain = 0.0
            return np.zeros((n_out_frames, CHANNELS), dtype=np.float32)

        prev_gain = eff_gain if self._last_eff_gain is None else self._last_eff_gain
        self._last_eff_gain = eff_gain
        if abs(eff_gain - prev_gain) > 1e-4:
            ramp = np.linspace(prev_gain, eff_gain, n_out_frames, dtype=np.float32)[:, None]
            audio = audio * ramp
        elif abs(eff_gain - 1.0) > 1e-4:
            audio = audio * np.float32(eff_gain)

        return soft_limit_stereo(audio)


class LocalOutputManager:
    """Manages multiple synchronized local PC WASAPI render endpoints."""

    def __init__(
        self,
        timeline: MasterTimelineRingBuffer,
        get_target_delay_ms: Callable[[str], float],
    ):
        self.timeline = timeline
        self._get_target_delay_ms = get_target_delay_ms
        self._workers: Dict[str, LocalOutputWorker] = {}
        self._master_volume: float = 1.0
        self._master_muted: bool = False
        self._spatial_mode: str = "whole_home"
        self._spatial_roles: Dict[str, str] = {}
        self._loudness_db: Dict[str, float] = {}
        self._spatial_has_sub: bool = False
        self._spatial_crossover_hz: float = 120.0
        self._spatial_satellite_hpf: bool = True
        self._lock = threading.Lock()

    def active_device_ids(self) -> List[str]:
        with self._lock:
            return list(self._workers.keys())

    def get_worker(self, device_id: str) -> Optional[LocalOutputWorker]:
        with self._lock:
            return self._workers.get(device_id)

    def sync_devices(
        self,
        selected: List[AudioEndpointInfo],
        volumes: Dict[str, float],
    ) -> None:
        want_ids = {d.id: d for d in selected}
        with self._lock:
            for dev_id in list(self._workers.keys()):
                if dev_id not in want_ids:
                    self._workers[dev_id].stop()
                    del self._workers[dev_id]

            for dev_id, ep in want_ids.items():
                vol = volumes.get(dev_id, 1.0)
                if dev_id not in self._workers:
                    worker = LocalOutputWorker(
                        device=ep,
                        timeline=self.timeline,
                        get_target_delay_ms=self._get_target_delay_ms,
                        volume=vol,
                        master_volume=self._master_volume,
                        master_muted=self._master_muted,
                        loudness_db=self._loudness_db.get(dev_id, 0.0),
                    )
                    worker.set_spatial_config(
                        mode=self._spatial_mode,
                        role=self._spatial_roles.get(dev_id, "FULL"),
                        has_sub=self._spatial_has_sub,
                        crossover_hz=self._spatial_crossover_hz,
                        satellite_hpf=self._spatial_satellite_hpf,
                    )
                    worker.start()
                    self._workers[dev_id] = worker
                else:
                    self._workers[dev_id].set_volume(vol)
                    self._workers[dev_id].set_master_volume(self._master_volume, self._master_muted)
                    self._workers[dev_id].set_spatial_config(
                        mode=self._spatial_mode,
                        role=self._spatial_roles.get(dev_id, "FULL"),
                        has_sub=self._spatial_has_sub,
                        crossover_hz=self._spatial_crossover_hz,
                        satellite_hpf=self._spatial_satellite_hpf,
                    )

    def apply_spatial_configs(
        self,
        *,
        mode: str,
        role_map: Dict[str, str],
        has_sub: bool,
        crossover_hz: float,
        satellite_hpf: bool,
    ) -> None:
        with self._lock:
            self._spatial_mode = mode
            self._spatial_roles = dict(role_map)
            self._spatial_has_sub = bool(has_sub)
            self._spatial_crossover_hz = float(crossover_hz)
            self._spatial_satellite_hpf = bool(satellite_hpf)
            for dev_id, w in self._workers.items():
                w.set_spatial_config(
                    mode=self._spatial_mode,
                    role=self._spatial_roles.get(dev_id, "FULL"),
                    has_sub=self._spatial_has_sub,
                    crossover_hz=self._spatial_crossover_hz,
                    satellite_hpf=self._spatial_satellite_hpf,
                )

    def set_volume(self, device_id: str, volume: float, muted: Optional[bool] = None) -> None:
        with self._lock:
            w = self._workers.get(device_id)
            if w:
                w.set_volume(volume, muted)

    def set_master_volume(self, volume: float, muted: Optional[bool] = None) -> None:
        with self._lock:
            self._master_volume = float(np.clip(volume, 0.0, 1.5))
            if muted is not None:
                self._master_muted = bool(muted)
            for w in self._workers.values():
                w.set_master_volume(self._master_volume, self._master_muted)

    def set_loudness_db(self, device_id: str, db: float) -> None:
        clamped = float(np.clip(db, -12.0, 6.0))
        with self._lock:
            self._loudness_db[device_id] = clamped
            w = self._workers.get(device_id)
            if w:
                w.set_loudness_db(clamped)

    def apply_loudness_map(self, db_map: Dict[str, float]) -> None:
        with self._lock:
            self._loudness_db = {k: float(np.clip(v, -12.0, 6.0)) for k, v in db_map.items()}
            for dev_id, w in self._workers.items():
                w.set_loudness_db(self._loudness_db.get(dev_id, 0.0))

    def reset_all_tracking(self) -> None:
        """Reset fractional read pointers & PI integrators after a MasterTimelineRingBuffer reset."""
        with self._lock:
            for w in self._workers.values():
                w.reset_tracking()

    def set_calibration_solo(self, active_device_id: Optional[str], delay_ms: Optional[float]) -> None:
        """During calibration, solo one local output at fixed `delay_ms` (or mute all if active_device_id is None)."""
        with self._lock:
            for dev_id, w in self._workers.items():
                if delay_ms is None:
                    # Exit calibration override -> resume normal sync
                    w.set_calibration_override(muted=False, delay_ms=None)
                else:
                    is_target = (dev_id == active_device_id)
                    w.set_calibration_override(muted=(not is_target), delay_ms=delay_ms)

    def stop_all(self) -> None:
        with self._lock:
            for w in self._workers.values():
                w.stop()
            self._workers.clear()

    def telemetry(self) -> List[LocalOutputTelemetry]:
        with self._lock:
            return [w.get_telemetry() for w in self._workers.values()]
