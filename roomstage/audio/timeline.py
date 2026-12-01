"""Thread-safe 48kHz stereo master timeline ring buffer with exact host_ms <-> sample_index mapping."""

from __future__ import annotations

import threading
import time
from typing import Optional, Tuple

import numpy as np


class MasterTimelineRingBuffer:
    """Stores recent master-timeline stereo Float32 PCM indexed by monotonic sample_index.

    Maintains an exact smoothed mapping between host monotonic clock (perf_counter_ms)
    and sample_index so BOTH local PC WASAPI outputs and LAN phone AudioWorklets
    reference the exact same sample-clock equation with zero systematic offset.
    """

    def __init__(self, sample_rate: int = 48000, capacity_seconds: float = 4.0, channels: int = 2):
        self.sample_rate = int(sample_rate)
        self.channels = int(channels)
        self.capacity = int(round(self.sample_rate * capacity_seconds))
        self._buf = np.zeros((self.capacity, self.channels), dtype=np.float32)
        self._lock = threading.RLock()
        self._write_pos: int = 0  # next sample_index to write (END of latest written frame)
        self._ref_sample_idx: int = 0
        self._ref_host_ms: float = 0.0  # smoothed host_ms corresponding exactly to _ref_sample_idx
        self._rms_level: float = 0.0

    @property
    def write_pos(self) -> int:
        with self._lock:
            return self._write_pos

    @property
    def last_write_pts_ms(self) -> float:
        with self._lock:
            return self._ref_host_ms

    @property
    def rms_level(self) -> float:
        return self._rms_level

    def reset(self) -> None:
        with self._lock:
            self._buf.fill(0.0)
            self._write_pos = 0
            self._ref_sample_idx = 0
            self._ref_host_ms = 0.0
            self._rms_level = 0.0

    def write(self, frames: np.ndarray, pts_ms: float | None = None) -> Tuple[int, float]:
        """Append stereo float32 frames (N, channels).

        `pts_ms` is the host perf_counter_ms of the FIRST sample of `frames`.
        Returns (start_sample_index, pts_ms).
        """
        arr = np.asarray(frames, dtype=np.float32)
        if arr.ndim == 1:
            arr = np.repeat(arr[:, None], self.channels, axis=1)
        elif arr.shape[1] != self.channels:
            if arr.shape[1] == 1:
                arr = np.repeat(arr, self.channels, axis=1)
            else:
                arr = arr[:, : self.channels]

        n = arr.shape[0]
        if n == 0:
            with self._lock:
                return self._write_pos, pts_ms or (time.perf_counter() * 1000.0)

        frame_dur_ms = (n / float(self.sample_rate)) * 1000.0
        start_pts_ms = pts_ms if pts_ms is not None else (time.perf_counter() * 1000.0 - frame_dur_ms)
        end_pts_ms = start_pts_ms + frame_dur_ms
        rms = float(np.sqrt(np.mean(arr * arr) + 1e-12))

        with self._lock:
            start_idx = self._write_pos
            if n >= self.capacity:
                arr = arr[-self.capacity :]
                n = self.capacity
                start_idx = self._write_pos + (frames.shape[0] - n)
                self._write_pos = start_idx

            pos = self._write_pos % self.capacity
            first = min(n, self.capacity - pos)
            self._buf[pos : pos + first] = arr[:first]
            rem = n - first
            if rem > 0:
                self._buf[0:rem] = arr[first:]

            self._write_pos += n

            # Smooth the (sample_index <-> host_ms) clock anchor to eliminate WASAPI callback jitter
            # while tracking real capture clock drift accurately over hours.
            if self._ref_host_ms <= 0.0:
                self._ref_sample_idx = self._write_pos
                self._ref_host_ms = end_pts_ms
            else:
                predicted_end_ms = self._ref_host_ms + ((self._write_pos - self._ref_sample_idx) / float(self.sample_rate)) * 1000.0
                err = end_pts_ms - predicted_end_ms
                if abs(err) > 120.0:
                    self._ref_host_ms = end_pts_ms
                else:
                    self._ref_host_ms = predicted_end_ms + 0.04 * err
                self._ref_sample_idx = self._write_pos

            smoothed_start_pts_ms = self._ref_host_ms - frame_dur_ms
            self._rms_level = 0.7 * self._rms_level + 0.3 * rms
            return start_idx, smoothed_start_pts_ms

    def host_ms_to_sample_pos(self, host_ms: float) -> Optional[float]:
        """Convert any host perf_counter_ms timestamp to the exact fractional master sample_index."""
        with self._lock:
            if self._write_pos == 0 or self._ref_host_ms <= 0.0:
                return None
            return float(self._ref_sample_idx) + (host_ms - self._ref_host_ms) * (self.sample_rate / 1000.0)

    def estimate_live_write_pos(self, now_ms: float | None = None) -> float:
        """Estimate the continuous master write position at `now_ms` without frame-length bias."""
        now = now_ms if now_ms is not None else (time.perf_counter() * 1000.0)
        with self._lock:
            if self._write_pos == 0 or self._ref_host_ms <= 0.0:
                return float(self._write_pos)
            dt_ms = max(-30.0, min(60.0, now - self._ref_host_ms))
            return float(self._ref_sample_idx) + dt_ms * (self.sample_rate / 1000.0)

    def read_resampled(
        self,
        start_pos: float,
        out_frames: int,
        rate: float = 1.0,
    ) -> Tuple[np.ndarray, float, bool]:
        """Read `out_frames` starting at fractional `start_pos` with playback `rate`.

        Returns (audio_float32[out_frames, channels], next_pos, underrun_or_stale).
        """
        out = np.zeros((out_frames, self.channels), dtype=np.float32)
        if out_frames <= 0:
            return out, start_pos, False

        with self._lock:
            wpos = self._write_pos
            if wpos <= 2:
                return out, start_pos, True

            oldest = max(0, wpos - self.capacity + 2)
            newest = wpos - 2

            positions = start_pos + np.arange(out_frames, dtype=np.float64) * float(rate)
            next_pos = start_pos + out_frames * float(rate)

            valid = (positions >= oldest) & (positions <= newest)
            underrun = not bool(np.all(valid))

            if np.any(valid):
                vpos = positions[valid]
                idx0 = np.floor(vpos).astype(np.int64)
                frac = (vpos - idx0).astype(np.float32)[:, None]
                r0 = idx0 % self.capacity
                r1 = (idx0 + 1) % self.capacity
                out[valid] = self._buf[r0] * (1.0 - frac) + self._buf[r1] * frac

            return out, next_pos, underrun
