"""Minimum-delay envelope & robust linear drift clock filter (Python reference + server diagnostics).

Mirrors roomstage/web/client/sync-clock.js so both server simulations and browser clients
share identical jitter-resilient clock estimation mathematics.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Deque, Optional, Tuple

import numpy as np


@dataclass
class ClockSample:
    client_ms: float
    offset_ms: float  # host_ms - client_ms
    rtt_ms: float


class RobustClockFilter:
    """Rejects Wi-Fi congestion spikes using lowest-20% RTT envelope + Theil-Sen drift fit."""

    def __init__(self, window_size: int = 80, max_age_ms: float = 60000.0):
        self.window_size = int(window_size)
        self.max_age_ms = float(max_age_ms)
        self._samples: Deque[ClockSample] = deque(maxlen=self.window_size)
        self._anchor_t: float = 0.0
        self._offset_ms: float = 0.0
        self._drift_ppm: float = 0.0
        self._min_rtt_ms: float = float("inf")
        self._jitter_ms: float = 0.0
        self._ready: bool = False

    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def min_rtt_ms(self) -> float:
        return 0.0 if not np.isfinite(self._min_rtt_ms) else self._min_rtt_ms

    @property
    def jitter_ms(self) -> float:
        return self._jitter_ms

    @property
    def drift_ppm(self) -> float:
        return self._drift_ppm

    def reset(self) -> None:
        self._samples.clear()
        self._anchor_t = 0.0
        self._offset_ms = 0.0
        self._drift_ppm = 0.0
        self._min_rtt_ms = float("inf")
        self._jitter_ms = 0.0
        self._ready = False

    def observe(self, t0: float, t1: float, t2: float, t3: float) -> bool:
        """Process 4-timestamp NTP exchange: client send t0, host recv t1, host send t2, client recv t3."""
        if not all(np.isfinite([t0, t1, t2, t3])) or t3 < t0 or t2 < t1:
            return False
        rtt = (t3 - t0) - (t2 - t1)
        if rtt < -1.0 or rtt > 1500.0:
            return False
        rtt = max(0.0, rtt)
        offset = ((t1 - t0) + (t2 - t3)) * 0.5
        mid_client = 0.5 * (t0 + t3)

        self._samples.append(ClockSample(client_ms=mid_client, offset_ms=offset, rtt_ms=rtt))
        while self._samples and (mid_client - self._samples[0].client_ms) > self.max_age_ms:
            self._samples.popleft()

        self._recompute()
        return self._ready

    def _recompute(self) -> None:
        n = len(self._samples)
        if n == 0:
            self._ready = False
            return

        rtts = np.array([s.rtt_ms for s in self._samples], dtype=np.float64)
        self._min_rtt_ms = float(np.min(rtts))
        q75, q25 = np.percentile(rtts, [75, 25]) if n >= 4 else (float(np.max(rtts)), self._min_rtt_ms)
        iqr = float(q75 - q25)
        self._jitter_ms = round(iqr, 2)

        # Keep lowest-20% RTT packets (minimum 3 samples) within congestion gate
        gate = self._min_rtt_ms + max(15.0, 2.0 * iqr)
        ordered = sorted(self._samples, key=lambda s: s.rtt_ms)
        keep_n = max(3, int(np.ceil(n * 0.25)))
        best = [s for s in ordered[:keep_n] if s.rtt_ms <= gate]
        if not best:
            best = ordered[: min(3, n)]

        best.sort(key=lambda s: s.client_ms)
        ts = np.array([s.client_ms for s in best], dtype=np.float64)
        offs = np.array([s.offset_ms for s in best], dtype=np.float64)

        anchor = float(ts[-1])
        dt = ts - anchor

        # Estimate drift ppm only once time span >= 4s and >= 5 good samples
        drift_slope = 0.0
        if len(best) >= 5 and (ts[-1] - ts[0]) >= 4000.0:
            # Theil-Sen median pairwise slope (immune to asymmetric outliers)
            slopes = []
            for i in range(len(best)):
                for j in range(i + 1, len(best)):
                    dx = ts[j] - ts[i]
                    if dx >= 1000.0:
                        slopes.append((offs[j] - offs[i]) / dx)
            if slopes:
                raw_slope = float(np.median(slopes))
                # Physical crystal drift is well within ±500 ppm
                drift_slope = float(np.clip(raw_slope, -500e-6, 500e-6))

        residuals = offs - drift_slope * dt
        offset_at_anchor = float(np.median(residuals))

        self._anchor_t = anchor
        self._offset_ms = offset_at_anchor
        self._drift_ppm = round(drift_slope * 1e6, 2)
        self._ready = n >= 3

    def client_to_host_ms(self, client_ms: float) -> float:
        if not self._ready:
            return client_ms + self._offset_ms
        return client_ms + self._offset_ms + (self._drift_ppm * 1e-6) * (client_ms - self._anchor_t)

    def host_to_client_ms(self, host_ms: float) -> float:
        if not self._ready:
            return host_ms - self._offset_ms
        # Invert: host = client + offset + s*(client - anchor) => client = (host - offset + s*anchor)/(1+s)
        s = self._drift_ppm * 1e-6
        return (host_ms - self._offset_ms + s * self._anchor_t) / (1.0 + s)
