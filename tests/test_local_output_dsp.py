"""Regression tests for PC local output soft-knee limiting, jitter smoothing, and clickless resync."""

from __future__ import annotations

import time

import numpy as np

from roomstage.audio.devices import AudioEndpointInfo
from roomstage.audio.local_outputs import LocalOutputWorker, soft_limit_stereo
from roomstage.audio.spatial_dsp import SpatialChannelProcessor
from roomstage.audio.timeline import MasterTimelineRingBuffer


def _make_dummy_device() -> AudioEndpointInfo:
    return AudioEndpointInfo(
        id="render_test_pc",
        index=0,
        name="扬声器 (Realtek(R) Audio)",
        kind="render",
        channels=2,
        default_sample_rate=48000,
    )


def test_soft_limit_stereo_transparent_below_knee_and_smooth_above():
    sr = 48000
    t = np.arange(960, dtype=np.float32) / float(sr)

    # Below knee (0.88): strictly bit-exact unity passthrough
    clean = np.column_stack((0.85 * np.sin(2.0 * np.pi * 60.0 * t), 0.70 * np.cos(2.0 * np.pi * 120.0 * t))).astype(
        np.float32
    )
    out_clean = soft_limit_stereo(clean)
    assert np.array_equal(out_clean, clean)

    # Overdriven bass (1.5x): smoothly compressed strictly below 0.96 ceiling, monotonic & no NaN
    hot_bass = np.column_stack((1.5 * np.sin(2.0 * np.pi * 60.0 * t), -1.5 * np.sin(2.0 * np.pi * 60.0 * t))).astype(
        np.float32
    )
    out_hot = soft_limit_stereo(hot_bass)
    assert float(np.max(np.abs(out_hot))) <= 0.9601
    assert float(np.max(np.abs(out_hot))) > 0.94

    # Verify monotonicity across the knee (0.88 -> 2.0) — no folding or kinks
    ramp = np.linspace(0.0, 2.0, 2000, dtype=np.float32)[:, None]
    ramp_stereo = np.repeat(ramp, 2, axis=1)
    lim_ramp = soft_limit_stereo(ramp_stereo)[:, 0]
    assert np.all(np.diff(lim_ramp) >= -1e-6)
    assert float(lim_ramp[-1]) <= 0.9601

    # Non-finite input is sanitized safely
    bad = np.array([[np.nan, np.inf], [-np.inf, 0.5]], dtype=np.float32)
    sanitized = soft_limit_stereo(bad)
    assert np.all(np.isfinite(sanitized))
    assert float(np.max(np.abs(sanitized))) <= 0.9601


def test_spatial_lr24_preserves_headroom_before_output_gain():
    """LR24 phase dispersion on loud bass/passband square wave must not hard-clip at +-1.0 before master_volume attenuation."""
    sr = 48000
    t = np.arange(sr // 2, dtype=np.float32) / float(sr)
    # 160Hz square-like passband wave at +-0.98 overshoots > 1.2 through 120Hz LR24 HPF due to phase dispersion
    sig = (0.98 * np.tanh(6.0 * np.sin(2.0 * np.pi * 160.0 * t))).astype(np.float32)
    stereo = np.column_stack((sig, sig))

    proc = SpatialChannelProcessor(sample_rate=sr)
    proc.configure(mode="multi_stereo", role="L", has_sub=True, crossover_hz=120.0, satellite_hpf=True)
    out = proc.process(stereo)
    peak = float(np.max(np.abs(out)))
    # Filter overshoot exceeds 1.0 without being flat-topped at 1.000
    assert peak > 1.05, f"Expected LR24 phase-dispersion overshoot > 1.05, got {peak:.4f}"
    # After 0.36 master volume attenuation, waveform stays completely unclipped well below knee
    attenuated = soft_limit_stereo(out * np.float32(0.36))
    assert np.allclose(attenuated, out * np.float32(0.36), atol=1e-6)


def test_local_output_worker_jitter_slew_limit_and_clickless_resync():
    sr = 48000
    tl = MasterTimelineRingBuffer(sample_rate=sr, capacity_seconds=4.0)
    now_ms = time.perf_counter() * 1000.0

    # Pre-fill 1.2s of continuous 60Hz bass wave into timeline ending slightly ahead of now_ms
    total_samples = int(sr * 1.2)
    t = np.arange(total_samples, dtype=np.float32) / float(sr)
    wave = np.column_stack((0.95 * np.sin(2.0 * np.pi * 60.0 * t), 0.95 * np.sin(2.0 * np.pi * 60.0 * t))).astype(
        np.float32
    )
    frame_n = 960
    start_pts = now_ms - 1000.0
    for off in range(0, total_samples, frame_n):
        tl.write(wave[off : off + frame_n], pts_ms=start_pts + (off / sr) * 1000.0)

    delay_box = [200.0]
    worker = LocalOutputWorker(
        device=_make_dummy_device(),
        timeline=tl,
        get_target_delay_ms=lambda _did: delay_box[0],
        volume=1.35,  # intentionally > 1.0 to verify soft limiter ceiling
        master_volume=1.0,
    )

    # First block locks onto target_pos cleanly
    blk0 = worker._render_timeline_block(480)
    assert blk0.shape == (480, 2)
    assert float(np.max(np.abs(blk0))) <= 0.9601
    rate0 = worker._last_rate

    # Inject a sudden +25ms target jump -> rate must slew smoothly (<= 500 ppm/block)
    delay_box[0] = 175.0
    blk1 = worker._render_timeline_block(480)
    assert abs(worker._last_rate - rate0) <= 0.000501
    assert float(np.max(np.abs(blk1))) <= 0.9601

    # Advance until block ends away from zero-crossing, then trigger an 80ms target jump (hard resync)
    prev_end_sample = float(blk1[-1, 0])
    for _ in range(4):
        if abs(prev_end_sample) > 0.25:
            break
        blk1 = worker._render_timeline_block(480)
        prev_end_sample = float(blk1[-1, 0])
    assert abs(prev_end_sample) > 0.25

    delay_box[0] = 95.0  # +80ms jump in target_pos while worker._read_pos stays at prev_end
    blk_resync = worker._render_timeline_block(480)
    # Sample 0 must continue smoothly from old cursor (no vertical cliff to 0.0!)
    assert abs(float(blk_resync[0, 0]) - prev_end_sample) < 0.08, (
        f"Clickless resync failed: prev_end={prev_end_sample:.4f}, next_start={float(blk_resync[0, 0]):.4f}"
    )
    assert float(np.max(np.abs(blk_resync))) <= 0.9601
