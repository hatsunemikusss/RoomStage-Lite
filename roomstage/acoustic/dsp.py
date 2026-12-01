"""Acoustic DSP: Log-Chirp probe generator and band-limited GCC-PHAT first-arrival estimator."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np

from roomstage.config import SAMPLE_RATE


@dataclass
class BurstEstimate:
    delay_ms: float
    snr_db: float
    peak_ratio: float
    detected: bool
    correlation_preview: List[float]


@dataclass
class AggregatedAcousticResult:
    detected: bool
    measured_ms: float
    snr_db: float
    spread_ms: float
    confidence: float
    valid_bursts: int
    total_bursts: int
    correlation_preview: List[float]


def generate_log_chirp(
    sample_rate: int = SAMPLE_RATE,
    duration_s: float = 0.25,
    f0: float = 600.0,
    f1: float = 6000.0,
    amplitude: float = 0.5,
    fade_ms: float = 10.0,
) -> np.ndarray:
    """Generate a Hann-windowed logarithmic sine sweep (mono Float32).

    600Hz-6000Hz avoids low-frequency room rumble and Bluetooth high-frequency roll-off
    while keeping sharp autocorrelation peak width (<0.2ms).
    """
    n = int(round(sample_rate * duration_s))
    t = np.arange(n, dtype=np.float64) / float(sample_rate)
    k = np.log(f1 / f0) / duration_s
    phase = 2.0 * np.pi * f0 * (np.exp(k * t) - 1.0) / k
    sig = np.sin(phase)

    fade_samples = min(n // 4, int(round(sample_rate * fade_ms / 1000.0)))
    if fade_samples > 0:
        win = np.hanning(fade_samples * 2)
        sig[:fade_samples] *= win[:fade_samples]
        sig[-fade_samples:] *= win[fade_samples:]

    return (sig * amplitude).astype(np.float32)


def _next_pow2(n: int) -> int:
    p = 1
    while p < n:
        p <<= 1
    return p


def gcc_phat_delay_ms(
    recorded: np.ndarray,
    reference: np.ndarray,
    sample_rate: int = SAMPLE_RATE,
    f_min: float = 550.0,
    f_max: float = 6200.0,
    min_delay_ms: float = 0.0,
    max_delay_ms: float = 1200.0,
    snr_threshold_db: float = 10.0,
    first_arrival_window_ms: float = 15.0,
    first_arrival_ratio: float = 0.55,
    preview_bins: int = 120,
) -> BurstEstimate:
    """Estimate acoustic arrival delay (ms) of `reference` inside `recorded` via band-limited GCC-PHAT.

    Uses direct-path first-arrival selection to reject room wall reflections occurring slightly
    after the direct acoustic wave, plus 3-point parabolic sub-sample interpolation.
    """
    y = np.asarray(recorded, dtype=np.float64).ravel()
    x = np.asarray(reference, dtype=np.float64).ravel()
    if len(y) < len(x) or len(x) < 64:
        return BurstEstimate(0.0, 0.0, 0.0, False, [])

    y = y - np.mean(y)
    x = x - np.mean(x)
    if np.max(np.abs(y)) < 1e-6:
        return BurstEstimate(0.0, 0.0, 0.0, False, [])

    n_fft = _next_pow2(len(y) + len(x) - 1)
    Y = np.fft.rfft(y, n=n_fft)
    X = np.fft.rfft(x, n=n_fft)

    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sample_rate)
    band = (freqs >= f_min) & (freqs <= f_max)

    cross = Y * np.conj(X)
    mag = np.abs(cross)
    # Regularized PHAT weighting inside passband only
    med_mag = float(np.median(mag[band])) if np.any(band) else 1e-12
    eps = max(1e-12, med_mag * 0.05)
    weighted = np.zeros_like(cross)
    weighted[band] = cross[band] / (mag[band] + eps)

    corr = np.fft.irfft(weighted, n=n_fft)

    lo_idx = max(0, int(np.floor(min_delay_ms * sample_rate / 1000.0)))
    hi_idx = min(len(y) - len(x) + 1, int(np.ceil(max_delay_ms * sample_rate / 1000.0)))
    if hi_idx <= lo_idx + 4:
        return BurstEstimate(0.0, 0.0, 0.0, False, [])

    env = np.abs(corr[lo_idx:hi_idx])
    mad = float(np.median(env)) * 1.4826 + 1e-12
    global_rel = int(np.argmax(env))
    global_peak = float(env[global_rel])
    snr_db = float(20.0 * np.log10(max(global_peak / mad, 1e-6)))

    # First-arrival (direct-path) peak detection to avoid locking onto stronger room reflections
    chosen_rel = global_rel
    win_samples = int(round(first_arrival_window_ms * sample_rate / 1000.0))
    search_start = max(1, global_rel - win_samples)
    if search_start < global_rel - 2:
        thresh = max(global_peak * first_arrival_ratio, mad * 6.0)
        sub = env[search_start : global_rel + 1]
        # Find earliest local maximum above threshold
        for i in range(1, len(sub) - 1):
            if sub[i] >= thresh and sub[i] >= sub[i - 1] and sub[i] >= sub[i + 1]:
                chosen_rel = search_start + i
                break

    # 3-point parabolic sub-sample interpolation around chosen_rel
    frac = 0.0
    if 0 < chosen_rel < len(env) - 1:
        y0, y1, y2 = env[chosen_rel - 1], env[chosen_rel], env[chosen_rel + 1]
        denom = (y0 - 2.0 * y1 + y2)
        if abs(denom) > 1e-12:
            frac = float(np.clip(0.5 * (y0 - y2) / denom, -0.5, 0.5))

    delay_samples = float(lo_idx + chosen_rel) + frac
    delay_ms = delay_samples * 1000.0 / float(sample_rate)

    # Secondary peak ratio (compare chosen direct-path peak against background outside
    # the direct-arrival + early room reflection cluster)
    pre_guard = int(round(0.004 * sample_rate))
    post_guard = int(round(0.025 * sample_rate))
    mask = np.ones(len(env), dtype=bool)
    cluster_lo = max(0, chosen_rel - pre_guard)
    cluster_hi = min(len(env), max(chosen_rel, global_rel) + post_guard + 1)
    mask[cluster_lo:cluster_hi] = False
    bg_peak = float(np.max(env[mask])) if np.any(mask) else mad
    peak_ratio = float(env[chosen_rel] / (bg_peak + 1e-12))
    chosen_snr_db = float(20.0 * np.log10(max(env[chosen_rel] / mad, 1e-6)))

    # Downsampled correlation envelope around peak for UI visualization
    preview = _make_preview(env, chosen_rel, preview_bins)
    detected = chosen_snr_db >= snr_threshold_db and peak_ratio >= 1.25

    return BurstEstimate(
        delay_ms=round(delay_ms, 3),
        snr_db=round(chosen_snr_db, 2),
        peak_ratio=round(peak_ratio, 2),
        detected=detected,
        correlation_preview=preview,
    )


def _make_preview(env: np.ndarray, peak_idx: int, bins: int) -> List[float]:
    if len(env) == 0 or bins <= 0:
        return []
    # Show full search range binned by max pooling, normalized 0..1
    n = len(env)
    peak_val = float(np.max(env)) + 1e-12
    edges = np.linspace(0, n, bins + 1, dtype=int)
    out = []
    for i in range(bins):
        a, b = edges[i], max(edges[i] + 1, edges[i + 1])
        out.append(round(float(np.max(env[a:b]) / peak_val), 3))
    return out


def aggregate_bursts(bursts: List[BurstEstimate], outlier_ms: float = 8.0) -> AggregatedAcousticResult:
    """Aggregate multiple chirp bursts with outlier rejection (median + MAD consistency)."""
    total = len(bursts)
    valid = [b for b in bursts if b.detected]
    if not valid:
        best = max(bursts, key=lambda b: b.snr_db) if bursts else None
        return AggregatedAcousticResult(
            detected=False,
            measured_ms=0.0,
            snr_db=best.snr_db if best else 0.0,
            spread_ms=0.0,
            confidence=0.0,
            valid_bursts=0,
            total_bursts=total,
            correlation_preview=best.correlation_preview if best else [],
        )

    delays = np.array([b.delay_ms for b in valid], dtype=np.float64)
    med = float(np.median(delays))
    inliers = [b for b in valid if abs(b.delay_ms - med) <= outlier_ms]
    if not inliers:
        inliers = [min(valid, key=lambda b: abs(b.delay_ms - med))]

    inlier_delays = np.array([b.delay_ms for b in inliers], dtype=np.float64)
    final_ms = float(np.median(inlier_delays))
    spread_ms = float(np.max(inlier_delays) - np.min(inlier_delays)) if len(inlier_delays) > 1 else 0.0
    avg_snr = float(np.mean([b.snr_db for b in inliers]))

    # Confidence score 0..1 based on SNR, repeatability, and inlier ratio
    snr_score = float(np.clip((avg_snr - 10.0) / 20.0, 0.0, 1.0))
    spread_score = float(np.clip(1.0 - spread_ms / 6.0, 0.0, 1.0))
    ratio_score = len(inliers) / max(1, total)
    confidence = round(0.45 * snr_score + 0.35 * spread_score + 0.20 * ratio_score, 3)

    best_inlier = max(inliers, key=lambda b: b.snr_db)
    return AggregatedAcousticResult(
        detected=True,
        measured_ms=round(final_ms, 2),
        snr_db=round(avg_snr, 2),
        spread_ms=round(spread_ms, 2),
        confidence=confidence,
        valid_bursts=len(inliers),
        total_bursts=total,
        correlation_preview=best_inlier.correlation_preview,
    )
