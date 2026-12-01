"""Automated verification for Log-Chirp + GCC-PHAT acoustic delay estimation & multi-burst outlier rejection."""

import numpy as np
import pytest

from roomstage.acoustic.dsp import (
    BurstEstimate,
    aggregate_bursts,
    gcc_phat_delay_ms,
    generate_log_chirp,
)


def _synthesize_recording(
    chirp: np.ndarray,
    delay_ms: float,
    sr: int = 48000,
    total_ms: float = 1000.0,
    snr_db: float = 20.0,
    echo_delay_ms: float | None = None,
    echo_gain: float = 0.0,
    invert_polarity: bool = False,
    seed: int = 42,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n_total = int(round(total_ms * sr / 1000.0))
    sig = np.zeros(n_total, dtype=np.float64)

    # Fractional-sample accurate placement via FFT shift
    d_samples = delay_ms * sr / 1000.0
    d_int = int(np.floor(d_samples))
    d_frac = d_samples - d_int

    n_c = len(chirp)
    # Apply sub-sample shift in frequency domain
    freqs = np.fft.rfftfreq(n_c)
    shifted = np.fft.irfft(np.fft.rfft(chirp.astype(np.float64)) * np.exp(-2j * np.pi * freqs * d_frac), n=n_c)
    if invert_polarity:
        shifted = -shifted
    sig[d_int : d_int + n_c] += shifted

    if echo_delay_ms is not None and echo_gain > 0:
        e_int = int(round((delay_ms + echo_delay_ms) * sr / 1000.0))
        if e_int + n_c < n_total:
            sig[e_int : e_int + n_c] += shifted * echo_gain

    sig_power = float(np.mean(chirp.astype(np.float64) ** 2))
    noise_power = sig_power / (10.0 ** (snr_db / 10.0))
    noise = rng.normal(0.0, np.sqrt(noise_power), size=n_total)
    return (sig + noise).astype(np.float32)


@pytest.mark.parametrize("true_delay_ms", [23.45, 118.72, 241.15])
@pytest.mark.parametrize("snr_db", [20.0, 10.0])
def test_gcc_phat_accuracy_under_noise(true_delay_ms: float, snr_db: float):
    chirp = generate_log_chirp(48000, duration_s=0.25)
    rec = _synthesize_recording(chirp, true_delay_ms, snr_db=snr_db, seed=int(true_delay_ms * 10 + snr_db))
    est = gcc_phat_delay_ms(rec, chirp, sample_rate=48000, max_delay_ms=600.0)
    assert est.detected is True
    assert abs(est.delay_ms - true_delay_ms) < 0.35, f"Expected {true_delay_ms}, got {est.delay_ms}"
    assert est.snr_db > 10.0
    assert len(est.correlation_preview) == 120


def test_gcc_phat_direct_path_rejects_stronger_room_reflection():
    """Even when a wall reflection +8ms later is louder than the direct path, first-arrival locks onto direct path."""
    chirp = generate_log_chirp(48000, duration_s=0.25)
    true_ms = 86.30
    rec = _synthesize_recording(
        chirp,
        delay_ms=true_ms,
        snr_db=22.0,
        echo_delay_ms=8.0,
        echo_gain=1.25,  # wall reflection stronger than direct arrival
        seed=7,
    )
    est = gcc_phat_delay_ms(rec, chirp, sample_rate=48000, max_delay_ms=500.0)
    assert est.detected is True
    assert abs(est.delay_ms - true_ms) < 0.5, f"Locked onto reflection? got {est.delay_ms} vs {true_ms}"


def test_gcc_phat_handles_inverted_speaker_polarity():
    chirp = generate_log_chirp(48000, duration_s=0.25)
    rec = _synthesize_recording(chirp, delay_ms=145.6, snr_db=18.0, invert_polarity=True, seed=99)
    est = gcc_phat_delay_ms(rec, chirp, sample_rate=48000, max_delay_ms=500.0)
    assert est.detected is True
    assert abs(est.delay_ms - 145.6) < 0.35


def test_aggregate_bursts_rejects_single_clap_outlier():
    bursts = [
        BurstEstimate(delay_ms=162.1, snr_db=24.0, peak_ratio=4.5, detected=True, correlation_preview=[0.1, 1.0]),
        BurstEstimate(delay_ms=410.5, snr_db=14.0, peak_ratio=1.8, detected=True, correlation_preview=[0.1, 1.0]),
        BurstEstimate(delay_ms=162.4, snr_db=25.5, peak_ratio=5.1, detected=True, correlation_preview=[0.1, 1.0]),
    ]
    agg = aggregate_bursts(bursts, outlier_ms=8.0)
    assert agg.detected is True
    assert agg.valid_bursts == 2
    assert abs(agg.measured_ms - 162.25) < 0.3
    assert agg.spread_ms < 0.5
    assert agg.confidence > 0.7
