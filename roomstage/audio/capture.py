"""Continuous WASAPI system audio capture engine writing to MasterTimelineRingBuffer.

Uses non-blocking PortAudio callbacks plus a silence heartbeat timer so that:
- Stopping capture is instantaneous (never hangs in blocking stream.read() during silence).
- WASAPI Loopback devices that pause callbacks during complete silence still advance the
  48kHz master timeline smoothly without starving local outputs or phone clients.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from math import gcd
from typing import Callable, List, Optional

import numpy as np
from scipy.signal import resample_poly

from roomstage.audio.devices import AudioEndpointInfo
from roomstage.audio.pa_host import pa_host
from roomstage.audio.rt_priority import register_mmcss_pro_audio, revert_mmcss_pro_audio
from roomstage.audio.timeline import MasterTimelineRingBuffer
from roomstage.config import CHANNELS, FRAME_MS, FRAME_SAMPLES, SAMPLE_RATE

try:
    import pyaudiowpatch as pyaudio
except ImportError:  # pragma: no cover
    pyaudio = None

logger = logging.getLogger(__name__)

FrameCallback = Callable[[np.ndarray, int, float, int], None]
# Args: (float32_stereo[FRAME_SAMPLES, 2], sample_index, capture_pts_ms, seq)


class AudioCaptureEngine:
    """Captures 48kHz stereo system audio from a WASAPI loopback or CABLE Output device."""

    def __init__(self, timeline: MasterTimelineRingBuffer, target_sr: int = SAMPLE_RATE):
        self.timeline = timeline
        self.target_sr = int(target_sr)
        self._callbacks: List[FrameCallback] = []
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._device: Optional[AudioEndpointInfo] = None
        self._seq: int = 0
        self._running: bool = False
        self._status: str = "空闲"
        self._error: Optional[str] = None
        self._muted_for_calibration: bool = False
        self._output_suspended: bool = False

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def status(self) -> str:
        return self._status

    @property
    def error(self) -> Optional[str]:
        return self._error

    @property
    def current_device(self) -> Optional[AudioEndpointInfo]:
        return self._device

    def set_calibration_mute(self, muted: bool) -> None:
        self._muted_for_calibration = bool(muted)

    def set_output_suspended(self, suspended: bool) -> None:
        self._output_suspended = bool(suspended)

    def add_frame_callback(self, cb: FrameCallback) -> None:
        with self._lock:
            if cb not in self._callbacks:
                self._callbacks.append(cb)

    def remove_frame_callback(self, cb: FrameCallback) -> None:
        with self._lock:
            if cb in self._callbacks:
                self._callbacks.remove(cb)

    def start(self, device: AudioEndpointInfo) -> None:
        self.stop()
        self._device = device
        self._stop_event.clear()
        self._error = None
        self._status = f"正在启动捕获：{device.name}"
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, name="RoomStage-Capture", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self._running = False
        self._status = "已停止"

    def _emit_frame(self, frame: np.ndarray, pts_ms: float) -> None:
        # Suspend both timeline writes and phone fan-out during calibration / test-tone / spatial tests
        # so the capture thread NEVER races with burst generators over MasterTimelineRingBuffer or phone queues.
        if self._output_suspended or self._muted_for_calibration:
            return
        sample_idx, smoothed_pts_ms = self.timeline.write(frame, pts_ms=pts_ms)
        self._seq = (self._seq + 1) & 0xFFFFFFFF
        with self._lock:
            cbs = list(self._callbacks)
        for cb in cbs:
            try:
                cb(frame, sample_idx, smoothed_pts_ms, self._seq)
            except Exception as cb_exc:
                logger.debug("Frame callback error: %s", cb_exc)

    def _run_loop(self) -> None:
        if pyaudio is None or self._device is None:
            self._error = "PyAudioWPatch 不可用或未选择捕获设备"
            self._running = False
            return

        dev = self._device
        stream = None
        mmcss_handle = register_mmcss_pro_audio()
        raw_q: queue.Queue[tuple[bytes, float]] = queue.Queue(maxsize=32)

        try:
            dev_info = pa_host.run_locked(lambda pa: pa.get_device_info_by_index(dev.index))
            in_sr = int(round(float(dev_info["defaultSampleRate"])))
            in_ch = max(1, min(2, int(dev_info["maxInputChannels"])))
            hw_chunk = max(128, int(round(in_sr * 0.01)))

            def _pa_callback(in_data, frame_count, time_info, status_flags):
                if self._stop_event.is_set():
                    return (None, pyaudio.paComplete)
                now_ms = time.perf_counter() * 1000.0
                if in_data:
                    if raw_q.full():
                        try:
                            raw_q.get_nowait()
                        except queue.Empty:
                            pass
                    try:
                        raw_q.put_nowait((in_data, now_ms))
                    except queue.Full:
                        pass
                return (None, pyaudio.paContinue)

            stream = pa_host.open_stream(
                format=pyaudio.paFloat32,
                channels=in_ch,
                rate=in_sr,
                input=True,
                input_device_index=dev.index,
                frames_per_buffer=hw_chunk,
                stream_callback=_pa_callback,
                start=False,
            )
            pa_host.start_stream(stream)

            self._status = f"正在捕获：{dev.name} ({in_sr}Hz)"
            logger.info("Capture started on [%d] %s @ %dHz %dch", dev.index, dev.name, in_sr, in_ch)

            pending = np.zeros((0, CHANNELS), dtype=np.float32)
            g = gcd(self.target_sr, in_sr)
            up, down = self.target_sr // g, in_sr // g
            silence_frame = np.zeros((FRAME_SAMPLES, CHANNELS), dtype=np.float32)
            frame_dur_ms = (FRAME_SAMPLES / float(self.target_sr)) * 1000.0
            silence_enter_ms = 150.0  # Only treat loopback as paused after >=150ms of zero callbacks
            now0 = time.perf_counter() * 1000.0
            last_real_audio_ms = now0
            in_silence_mode = False
            next_silence_emit_ms = now0

            while not self._stop_event.is_set():
                try:
                    raw, capture_end_ms = raw_q.get(timeout=0.02)
                except queue.Empty:
                    # Only emit heartbeat silence when WASAPI Loopback has genuinely paused (>=150ms).
                    # Never inject fake silence frames on normal 20-50ms Windows scheduler jitter!
                    now_ms = time.perf_counter() * 1000.0
                    if now_ms - last_real_audio_ms < silence_enter_ms:
                        continue
                    if not in_silence_mode:
                        in_silence_mode = True
                        pending = np.zeros((0, CHANNELS), dtype=np.float32)
                        next_silence_emit_ms = now_ms
                    # Pace silence frames strictly at 1x real time (never burst faster than 20ms/frame)
                    if now_ms >= next_silence_emit_ms:
                        self._emit_frame(silence_frame, next_silence_emit_ms - frame_dur_ms)
                        next_silence_emit_ms += frame_dur_ms
                        if now_ms - next_silence_emit_ms > 200.0:
                            next_silence_emit_ms = now_ms
                    continue

                last_real_audio_ms = capture_end_ms
                if in_silence_mode:
                    in_silence_mode = False
                    pending = np.zeros((0, CHANNELS), dtype=np.float32)

                block = np.frombuffer(raw, dtype=np.float32).reshape(-1, in_ch)
                if in_ch == 1:
                    block = np.repeat(block, 2, axis=1)

                if in_sr != self.target_sr:
                    block = resample_poly(block, up, down, axis=0).astype(np.float32)

                if pending.shape[0] == 0:
                    pending = block
                else:
                    pending = np.concatenate((pending, block), axis=0)

                # Anchor raw start PTS from capture_end_ms; MasterTimelineRingBuffer smooths out
                # WASAPI callback arrival jitter while tracking long-term crystal skew accurately.
                pending_start_pts_ms = capture_end_ms - (pending.shape[0] / float(self.target_sr)) * 1000.0

                while pending.shape[0] >= FRAME_SAMPLES:
                    frame = pending[:FRAME_SAMPLES]
                    pending = pending[FRAME_SAMPLES:]
                    pts_ms = pending_start_pts_ms
                    pending_start_pts_ms += frame_dur_ms
                    self._emit_frame(frame, pts_ms)

        except Exception as exc:
            self._error = f"捕获启动失败: {exc}"
            self._status = self._error
            logger.exception("Capture loop failed")
        finally:
            pa_host.close_stream(stream)
            revert_mmcss_pro_audio(mmcss_handle)
            self._running = False
