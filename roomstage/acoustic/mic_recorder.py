"""Unified reference microphone capture for acoustic calibration (PC local mic OR phone browser mic)."""

from __future__ import annotations

import logging
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from math import gcd
from typing import Deque, Optional, Tuple

import numpy as np
from scipy.signal import resample_poly

from roomstage.audio.devices import AudioEndpointInfo
from roomstage.audio.pa_host import pa_host
from roomstage.config import SAMPLE_RATE

try:
    import pyaudiowpatch as pyaudio
except ImportError:  # pragma: no cover
    pyaudio = None

logger = logging.getLogger(__name__)


class ReferenceMicStream(ABC):
    """Continuous 48kHz mono recording timeline aligned to host perf_counter_ms."""

    def __init__(self, sample_rate: int = SAMPLE_RATE, max_seconds: float = 60.0):
        self.sample_rate = int(sample_rate)
        self._lock = threading.RLock()
        self._chunks: Deque[Tuple[int, np.ndarray]] = deque()
        self._total_samples: int = 0
        self._max_samples: int = int(sample_rate * max_seconds)
        self._clock_pairs: Deque[Tuple[int, float]] = deque(maxlen=400)
        self._rms: float = 0.0
        self._running: bool = False
        self._error: Optional[str] = None
        self.input_latency_hint_ms: float = 15.0

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def rms_level(self) -> float:
        return self._rms

    @property
    def error(self) -> Optional[str]:
        return self._error

    def _append_mono_48k(self, mono: np.ndarray, end_host_ms: float) -> None:
        arr = np.asarray(mono, dtype=np.float32).ravel()
        if len(arr) == 0:
            return
        rms = float(np.sqrt(np.mean(arr * arr) + 1e-12))
        with self._lock:
            start_idx = self._total_samples
            self._chunks.append((start_idx, arr))
            self._total_samples += len(arr)
            self._clock_pairs.append((self._total_samples, float(end_host_ms)))
            self._rms = 0.65 * self._rms + 0.35 * rms

            # Trim older chunks beyond max_seconds
            cutoff = self._total_samples - self._max_samples
            while self._chunks and (self._chunks[0][0] + len(self._chunks[0][1])) < cutoff:
                self._chunks.popleft()

    def _fit_sample_to_host_ms(self) -> Optional[Tuple[float, float]]:
        """Return (samples_per_ms, host_ms_at_sample_0) via robust linear fit."""
        with self._lock:
            if len(self._clock_pairs) < 2:
                return None
            pairs = list(self._clock_pairs)

        s = np.array([p[0] for p in pairs], dtype=np.float64)
        t = np.array([p[1] for p in pairs], dtype=np.float64)
        if s[-1] - s[0] < 480:
            spm = self.sample_rate / 1000.0
            t0 = float(np.median(t - s / spm))
            return spm, t0

        # Anchor slope close to nominal 48 samples/ms, refine with least squares
        dt = t - t[0]
        ds = s - s[0]
        if dt[-1] <= 5.0:
            spm = self.sample_rate / 1000.0
        else:
            slope = float(np.dot(dt, ds) / (np.dot(dt, dt) + 1e-9))
            nominal = self.sample_rate / 1000.0
            # Reject crazy outliers outside ±5% of nominal clock
            spm = slope if abs(slope - nominal) / nominal < 0.05 else nominal
        t0 = float(np.median(t - s / spm))
        return spm, t0

    def extract_window(
        self,
        emit_host_ms: float,
        pre_ms: float = 20.0,
        duration_ms: float = 1400.0,
    ) -> Tuple[np.ndarray, float]:
        """Extract mono 48kHz audio starting at `emit_host_ms - pre_ms`.

        Returns (samples_float32, actual_window_start_host_ms).
        """
        fit = self._fit_sample_to_host_ms()
        if fit is None:
            return np.zeros(0, dtype=np.float32), emit_host_ms - pre_ms

        spm, t0 = fit
        want_start_ms = emit_host_ms - pre_ms
        want_start_sample = int(round((want_start_ms - t0) * spm))
        want_len = int(round(duration_ms * self.sample_rate / 1000.0))

        with self._lock:
            if not self._chunks:
                return np.zeros(0, dtype=np.float32), want_start_ms
            earliest = self._chunks[0][0]
            latest = self._total_samples

            s0 = max(earliest, want_start_sample)
            s1 = min(latest, want_start_sample + want_len)
            if s1 <= s0:
                return np.zeros(0, dtype=np.float32), t0 + s0 / spm

            out = np.zeros(s1 - s0, dtype=np.float32)
            for c_start, c_data in self._chunks:
                c_end = c_start + len(c_data)
                if c_end <= s0:
                    continue
                if c_start >= s1:
                    break
                ov_s = max(s0, c_start)
                ov_e = min(s1, c_end)
                out[ov_s - s0 : ov_e - s0] = c_data[ov_s - c_start : ov_e - c_start]

            actual_start_ms = t0 + s0 / spm
            return out, actual_start_ms

    @abstractmethod
    def start(self) -> None:
        ...

    @abstractmethod
    def stop(self) -> None:
        ...


class LocalMicStream(ReferenceMicStream):
    """Captures a Windows local WASAPI microphone continuously at 48kHz mono."""

    def __init__(self, device: AudioEndpointInfo, sample_rate: int = SAMPLE_RATE):
        super().__init__(sample_rate=sample_rate)
        self.device = device
        self.input_latency_hint_ms = max(5.0, float(device.default_low_latency_ms or 12.0))
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self.stop()
        self._stop_event.clear()
        self._error = None
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, name="RoomStage Lite-LocalMic", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self._running = False

    def _run_loop(self) -> None:
        if pyaudio is None:
            self._error = "PyAudioWPatch 不可用"
            self._running = False
            return

        import queue as _queue

        stream = None
        raw_q: _queue.Queue[tuple[bytes, float]] = _queue.Queue(maxsize=32)
        try:
            info = pa_host.run_locked(lambda pa: pa.get_device_info_by_index(self.device.index))
            in_sr = int(round(float(info["defaultSampleRate"])))
            in_ch = max(1, min(2, int(info["maxInputChannels"])))
            chunk = max(128, int(round(in_sr * 0.01)))
            g = gcd(self.sample_rate, in_sr)
            up, down = self.sample_rate // g, in_sr // g

            def _mic_cb(in_data, frame_count, time_info, status_flags):
                if self._stop_event.is_set():
                    return (None, pyaudio.paComplete)
                now_ms = time.perf_counter() * 1000.0
                if in_data:
                    if raw_q.full():
                        try:
                            raw_q.get_nowait()
                        except _queue.Empty:
                            pass
                    try:
                        raw_q.put_nowait((in_data, now_ms))
                    except _queue.Full:
                        pass
                return (None, pyaudio.paContinue)

            stream = pa_host.open_stream(
                format=pyaudio.paFloat32,
                channels=in_ch,
                rate=in_sr,
                input=True,
                input_device_index=self.device.index,
                frames_per_buffer=chunk,
                stream_callback=_mic_cb,
                start=False,
            )
            pa_host.start_stream(stream)
            logger.info("Local reference mic started: [%d] %s @ %dHz", self.device.index, self.device.name, in_sr)
            while not self._stop_event.is_set():
                try:
                    raw, now_ms = raw_q.get(timeout=0.05)
                except _queue.Empty:
                    continue
                blk = np.frombuffer(raw, dtype=np.float32).reshape(-1, in_ch)
                mono = blk[:, 0] if in_ch == 1 else np.mean(blk, axis=1)
                if in_sr != self.sample_rate:
                    mono = resample_poly(mono, up, down).astype(np.float32)
                self._append_mono_48k(mono, now_ms)
        except Exception as exc:
            self._error = f"麦克风打开失败: {exc}"
            logger.exception("LocalMicStream failed")
        finally:
            pa_host.close_stream(stream)
            self._running = False


class RemotePhoneMicStream(ReferenceMicStream):
    """Receives continuous mono PCM16 frames from a connected phone browser microphone."""

    def __init__(self, client_id: str, sample_rate: int = SAMPLE_RATE):
        super().__init__(sample_rate=sample_rate)
        self.client_id = client_id
        self.input_latency_hint_ms = 25.0

    def start(self) -> None:
        with self._lock:
            self._chunks.clear()
            self._clock_pairs.clear()
            self._total_samples = 0
            self._rms = 0.0
            self._error = None
            self._running = True

    def stop(self) -> None:
        self._running = False

    def push_pcm16(self, pcm_bytes: bytes, source_sr: int, end_host_ms: float) -> None:
        if not self._running or not pcm_bytes:
            return
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if source_sr != self.sample_rate and source_sr > 0:
            g = gcd(self.sample_rate, int(source_sr))
            samples = resample_poly(samples, self.sample_rate // g, int(source_sr) // g).astype(np.float32)
        self._append_mono_48k(samples, end_host_ms)
