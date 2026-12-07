"""Phase-matched multi-device spatial channel matrix & Linkwitz-Riley 4th-order (LR24) crossover DSP.

Design guarantees:
- Uses exact Audio EQ Cookbook bilinear-transform Butterworth Q=sqrt(0.5) biquads cascaded x2 (LR24).
- Matches the JavaScript implementation in audio-worklet.js and fallback-player.js sample-for-sample
  (< 1e-6 error) so a PC subwoofer + phone L/R satellites sum in-phase with flat 0 dB crossover response.
- Supports whole-home stereo (FULL) and multi-device spatial roles (L, R, SUB, C, SL, SR, FULL)
  with clickless crossfade on live mode/role switches.
"""

from __future__ import annotations

import math
import threading
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from scipy.signal import sosfilt

PLAYBACK_MODES = ("whole_home", "multi_stereo")
SPATIAL_ROLES = ("FULL", "L", "R", "SUB", "C", "SL", "SR")
SPATIAL_PRESETS = (
    "auto",
    "stereo_2_0",
    "sub_2_1",
    "front_3_0",
    "surround_4_0",
    "dual_stereo_4",
    "cinema_5_1",
    "custom",
)

ROLE_LABELS: Dict[str, Dict[str, str]] = {
    "FULL": {"short": "FULL", "zh": "全频立体声", "en": "FULL STEREO"},
    "L": {"short": "L", "zh": "左声道", "en": "LEFT"},
    "R": {"short": "R", "zh": "右声道", "en": "RIGHT"},
    "SUB": {"short": "SUB", "zh": "重低音", "en": "SUBWOOFER"},
    "C": {"short": "C", "zh": "中置人声", "en": "CENTER"},
    "SL": {"short": "SL", "zh": "左环绕", "en": "SURROUND L"},
    "SR": {"short": "SR", "zh": "右环绕", "en": "SURROUND R"},
}

BUTTERWORTH_Q = math.sqrt(0.5)  # 0.7071067811865476


def compute_biquad_coeffs(
    filter_type: str,
    cutoff_hz: float,
    sample_rate: float,
    q: float = BUTTERWORTH_Q,
) -> Tuple[float, float, float, float, float]:
    """Compute normalized Audio EQ Cookbook biquad coefficients (b0, b1, b2, a1, a2)."""
    sr = max(8000.0, float(sample_rate))
    fc = max(20.0, min(sr * 0.45, float(cutoff_hz)))
    w0 = 2.0 * math.pi * fc / sr
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    alpha = sin_w0 / (2.0 * float(q))
    a0 = 1.0 + alpha

    if filter_type == "lowpass":
        b0 = ((1.0 - cos_w0) * 0.5) / a0
        b1 = (1.0 - cos_w0) / a0
        b2 = b0
    elif filter_type == "highpass":
        b0 = ((1.0 + cos_w0) * 0.5) / a0
        b1 = -(1.0 + cos_w0) / a0
        b2 = b0
    else:
        raise ValueError(f"Unsupported biquad filter_type: {filter_type}")

    a1 = (-2.0 * cos_w0) / a0
    a2 = (1.0 - alpha) / a0
    return (b0, b1, b2, a1, a2)


def make_lr24_sos(filter_type: str, cutoff_hz: float, sample_rate: float) -> np.ndarray:
    """Build 2-section SOS array for 4th-order Linkwitz-Riley (24 dB/oct) lowpass or highpass."""
    b0, b1, b2, a1, a2 = compute_biquad_coeffs(filter_type, cutoff_hz, sample_rate, BUTTERWORTH_Q)
    sec = [b0, b1, b2, 1.0, a1, a2]
    return np.array([sec, sec], dtype=np.float64)


def make_single_biquad_sos(filter_type: str, cutoff_hz: float, sample_rate: float) -> np.ndarray:
    b0, b1, b2, a1, a2 = compute_biquad_coeffs(filter_type, cutoff_hz, sample_rate, BUTTERWORTH_Q)
    return np.array([[b0, b1, b2, 1.0, a1, a2]], dtype=np.float64)


class SpatialChannelProcessor:
    """Stateful per-output stereo matrix + LR24 crossover processor for PC local WASAPI outputs."""

    def __init__(self, sample_rate: int = 48000):
        self._lock = threading.Lock()
        self._sr: float = float(sample_rate)
        self._mode: str = "whole_home"
        self._role: str = "FULL"
        self._has_sub: bool = False
        self._crossover_hz: float = 120.0
        self._satellite_hpf: bool = True

        self._sos: Optional[np.ndarray] = None
        self._zi: Optional[np.ndarray] = None
        self._fade_total: int = 0
        self._fade_remaining: int = 0

    def configure(
        self,
        *,
        mode: str = "whole_home",
        role: str = "FULL",
        has_sub: bool = False,
        crossover_hz: float = 120.0,
        satellite_hpf: bool = True,
        sample_rate: Optional[int] = None,
    ) -> None:
        clean_mode = mode if mode in PLAYBACK_MODES else "whole_home"
        clean_role = role if role in SPATIAL_ROLES else "FULL"
        clean_fc = float(max(60.0, min(200.0, crossover_hz)))
        clean_hpf = bool(satellite_hpf)
        clean_sub = bool(has_sub)
        sr = float(sample_rate) if sample_rate is not None else self._sr

        with self._lock:
            changed = (
                clean_mode != self._mode
                or clean_role != self._role
                or clean_sub != self._has_sub
                or abs(clean_fc - self._crossover_hz) > 0.25
                or clean_hpf != self._satellite_hpf
                or abs(sr - self._sr) > 1.0
            )
            if not changed:
                return

            self._mode = clean_mode
            self._role = clean_role
            self._has_sub = clean_sub
            self._crossover_hz = clean_fc
            self._satellite_hpf = clean_hpf
            self._sr = sr
            self._rebuild_filter_locked()
            # 10ms clickless fade-in after live topology change
            self._fade_total = max(1, int(round(self._sr * 0.010)))
            self._fade_remaining = self._fade_total

    def reset_state(self) -> None:
        with self._lock:
            if self._sos is not None:
                self._zi = np.zeros((self._sos.shape[0], 2), dtype=np.float64)

    def _rebuild_filter_locked(self) -> None:
        if self._mode != "multi_stereo" or self._role == "FULL":
            self._sos = None
            self._zi = None
            return

        if self._role == "SUB":
            self._sos = make_lr24_sos("lowpass", self._crossover_hz, self._sr)
        elif self._role in ("L", "R", "C"):
            if self._has_sub and self._satellite_hpf:
                self._sos = make_lr24_sos("highpass", self._crossover_hz, self._sr)
            else:
                self._sos = None
        elif self._role in ("SL", "SR"):
            hp_fc = max(120.0, self._crossover_hz if (self._has_sub and self._satellite_hpf) else 120.0)
            sos_hp = make_lr24_sos("highpass", hp_fc, self._sr)
            sos_lp = make_single_biquad_sos("lowpass", 7500.0, self._sr)
            self._sos = np.vstack([sos_hp, sos_lp])
        else:
            self._sos = None

        self._zi = np.zeros((self._sos.shape[0], 2), dtype=np.float64) if self._sos is not None else None

    def process(self, stereo: np.ndarray) -> np.ndarray:
        """Process stereo Float32 block (N, 2) according to active spatial mode & role."""
        if stereo.size == 0:
            return stereo
        with self._lock:
            mode = self._mode
            role = self._role
            if mode != "multi_stereo" or role == "FULL":
                out = stereo
            else:
                left = stereo[:, 0].astype(np.float64, copy=False)
                right = stereo[:, 1].astype(np.float64, copy=False)

                if role == "L":
                    mono = left
                elif role == "R":
                    mono = right
                elif role in ("SUB", "C"):
                    mono = 0.5 * (left + right)
                elif role == "SL":
                    mono = 0.78 * left - 0.48 * right
                elif role == "SR":
                    mono = 0.78 * right - 0.48 * left
                else:
                    mono = 0.5 * (left + right)

                if self._sos is not None and self._zi is not None:
                    mono, self._zi = sosfilt(self._sos, mono, zi=self._zi)

                # Preserve headroom for LR24 phase-dispersion overshoot before output gain & soft limiter
                mono_f32 = np.clip(mono, -4.0, 4.0).astype(np.float32)
                out = np.column_stack((mono_f32, mono_f32))

            if self._fade_remaining > 0:
                n = out.shape[0]
                take = min(n, self._fade_remaining)
                start_step = self._fade_total - self._fade_remaining
                p = (start_step + np.arange(take, dtype=np.float32)) / float(self._fade_total)
                ramp = (0.5 - 0.5 * np.cos(np.pi * p))[:, None]
                out = out.copy()
                out[:take] *= ramp
                self._fade_remaining -= take

            return out


def _subwoofer_affinity_score(dev: Dict[str, Any]) -> Tuple[int, int]:
    """Higher score => better physical subwoofer candidate (PC/BT speakers beat phone tiny speakers)."""
    name = str(dev.get("device_name") or "").lower()
    dtype = str(dev.get("device_type") or "")
    # Dedicated speaker / BT speaker / soundbar is best for bass
    if any(k in name for k in ("音箱", "speaker", "sub", "soundbar", "小爱", "homepod", "jbl", "bose", "marshall")):
        return (3, 1 if dtype == "local" else 0)
    if dtype == "local":
        return (2, 0)
    return (1, 0)


def compute_preset_roles(
    devices: Sequence[Dict[str, Any]],
    preset: str = "auto",
) -> Dict[str, str]:
    """Assign optimal spatial roles across active devices for the requested preset.

    Each item in `devices` should contain `device_id`, `device_name`, and `device_type` ("local"|"phone").
    """
    devs = list(devices)
    n = len(devs)
    if n == 0:
        return {}
    if n == 1:
        return {devs[0]["device_id"]: "FULL"}

    eff_preset = preset
    if eff_preset == "auto":
        if n == 2:
            eff_preset = "stereo_2_0"
        elif n == 3:
            eff_preset = "sub_2_1"
        elif n == 4:
            eff_preset = "surround_4_0"
        else:
            eff_preset = "cinema_5_1"

    roles: Dict[str, str] = {}

    if eff_preset == "stereo_2_0":
        for idx, d in enumerate(devs):
            roles[d["device_id"]] = "L" if idx % 2 == 0 else "R"
        return roles

    if eff_preset == "sub_2_1":
        # Pick the strongest bass-capable speaker (e.g., BT speaker or PC speaker) as SUB
        sub_dev = max(devs, key=_subwoofer_affinity_score)
        roles[sub_dev["device_id"]] = "SUB"
        rest = [d for d in devs if d["device_id"] != sub_dev["device_id"]]
        for idx, d in enumerate(rest):
            roles[d["device_id"]] = "L" if idx % 2 == 0 else "R"
        return roles

    if eff_preset == "front_3_0":
        # Prefer PC main speaker as Center (under screen), others as L / R
        center_dev = max(devs, key=_subwoofer_affinity_score)
        roles[center_dev["device_id"]] = "C"
        rest = [d for d in devs if d["device_id"] != center_dev["device_id"]]
        for idx, d in enumerate(rest):
            roles[d["device_id"]] = "L" if idx % 2 == 0 else "R"
        return roles

    if eff_preset == "surround_4_0":
        order = ("L", "R", "SL", "SR")
        for idx, d in enumerate(devs):
            roles[d["device_id"]] = order[idx] if idx < len(order) else ("L" if idx % 2 == 0 else "R")
        return roles

    if eff_preset == "dual_stereo_4":
        for idx, d in enumerate(devs):
            roles[d["device_id"]] = "L" if idx % 2 == 0 else "R"
        return roles

    if eff_preset == "cinema_5_1":
        # Pick best bass speaker as SUB first if >= 4 devices
        remaining = list(devs)
        if len(remaining) >= 4:
            sub_dev = max(remaining, key=_subwoofer_affinity_score)
            roles[sub_dev["device_id"]] = "SUB"
            remaining = [d for d in remaining if d["device_id"] != sub_dev["device_id"]]
        order = ("L", "R", "C", "SL", "SR")
        for idx, d in enumerate(remaining):
            roles[d["device_id"]] = order[idx] if idx < len(order) else ("L" if idx % 2 == 0 else "R")
        return roles

    # Fallback: alternating L / R
    for idx, d in enumerate(devs):
        roles[d["device_id"]] = "L" if idx % 2 == 0 else "R"
    return roles


def swap_left_right_roles(role_map: Dict[str, str]) -> Dict[str, str]:
    """Swap L <-> R and SL <-> SR across all devices."""
    swap_tbl = {"L": "R", "R": "L", "SL": "SR", "SR": "SL"}
    return {did: swap_tbl.get(r, r) for did, r in role_map.items()}


def has_subwoofer(roles: Iterable[str]) -> bool:
    return any(r == "SUB" for r in roles)
