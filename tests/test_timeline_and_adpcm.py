"""Tests for MasterTimelineRingBuffer, stateless Stereo IMA-ADPCM codec, and binary framing."""

import numpy as np

from roomstage.audio.adpcm import decode_stereo_adpcm, encode_stereo_adpcm
from roomstage.audio.timeline import MasterTimelineRingBuffer
from roomstage.network.protocol import (
    CODEC_ADPCM,
    CODEC_PCM16,
    FRAME_TYPE_CALIBRATION,
    FRAME_TYPE_PLAYBACK,
    pack_audio_frame,
    unpack_audio_frame,
)


def test_timeline_ring_buffer_wraparound_and_multi_reader():
    ring = MasterTimelineRingBuffer(sample_rate=48000, capacity_seconds=0.5, channels=2)
    # Write 1.2 seconds (> 2x capacity) of stereo ramp
    total = 48000 + 9600
    t = np.arange(total, dtype=np.float32)
    stereo = np.column_stack((np.sin(2 * np.pi * 440 * t / 48000), np.cos(2 * np.pi * 660 * t / 48000)))

    for off in range(0, total, 960):
        ring.write(stereo[off : off + 960], pts_ms=off / 48.0)

    assert ring.write_pos == total
    # Read 480 samples at 100ms delay (rate=1.0)
    start_pos = float(total - 4800)
    out, next_pos, underrun = ring.read_resampled(start_pos, 480, rate=1.0)
    assert not underrun
    assert next_pos == start_pos + 480.0
    expected = stereo[total - 4800 : total - 4800 + 480]
    assert np.max(np.abs(out - expected)) < 1e-5

    # Read with slight fractional micro-resampling rate (1.004)
    out_r, next_r, underrun_r = ring.read_resampled(start_pos + 0.5, 480, rate=1.004)
    assert not underrun_r
    assert abs(next_r - (start_pos + 0.5 + 480 * 1.004)) < 1e-6
    assert out_r.shape == (480, 2)


def test_stereo_adpcm_roundtrip_snr_and_compression_ratio():
    t = np.arange(960, dtype=np.float64) / 48000.0
    left = np.round(0.6 * np.sin(2 * np.pi * 440.0 * t) * 32767).astype(np.int16)
    right = np.round(0.5 * np.sin(2 * np.pi * 880.0 * t + 0.7) * 32767).astype(np.int16)
    pcm = np.column_stack((left, right))

    encoded = encode_stereo_adpcm(pcm)
    # 960 stereo int16 samples = 3840 bytes; ADPCM should be ~968 bytes (~4:1 compression)
    assert len(encoded) == 8 + 2 * (960 // 2)
    decoded = decode_stereo_adpcm(encoded)
    assert decoded.shape == pcm.shape

    sig_pow = float(np.mean(pcm.astype(np.float64) ** 2))
    err_pow = float(np.mean((pcm.astype(np.float64) - decoded.astype(np.float64)) ** 2)) + 1e-9
    snr_db = 10.0 * np.log10(sig_pow / err_pow)
    assert snr_db > 35.0, f"ADPCM SNR too low: {snr_db:.2f} dB"


def test_binary_protocol_pack_unpack_both_codecs():
    t = np.arange(960, dtype=np.float32) / 48000.0
    stereo = np.column_stack((0.5 * np.sin(2 * np.pi * 500 * t), 0.4 * np.cos(2 * np.pi * 750 * t)))

    for codec, tol in [(CODEC_PCM16, 1e-4), (CODEC_ADPCM, 0.03)]:
        pkt = pack_audio_frame(
            stereo,
            seq=42,
            capture_pts_ms=12345.678,
            sample_index=960000,
            frame_type=FRAME_TYPE_PLAYBACK if codec == CODEC_ADPCM else FRAME_TYPE_CALIBRATION,
            codec=codec,
            burst_id=7,
        )
        hdr, out = unpack_audio_frame(pkt)
        assert hdr.seq == 42
        assert abs(hdr.capture_pts_ms - 12345.678) < 1e-6
        assert hdr.sample_index == 960000
        assert hdr.frame_count == 960
        assert hdr.burst_id == 7
        assert out.shape == (960, 2)
        assert float(np.max(np.abs(out - stereo))) < tol


def test_timeline_write_smooths_wasapi_callback_jitter():
    ring = MasterTimelineRingBuffer(sample_rate=48000, capacity_seconds=2.0, channels=2)
    frame = np.zeros((960, 2), dtype=np.float32)
    rng = np.random.default_rng(7)
    smoothed_pts = []
    # Simulate 200 frames (4 seconds) with +/- 18ms WASAPI callback arrival jitter + 50ppm crystal skew
    for k in range(200):
        true_pts = 1000.0 + k * 20.0 * (1.0 + 50e-6)
        jittered_pts = true_pts + (float(rng.uniform(-18.0, 18.0)) if k > 0 else 0.0)
        _, sm_pts = ring.write(frame, pts_ms=jittered_pts)
        smoothed_pts.append(sm_pts)

    deltas = np.diff(smoothed_pts)
    # Consecutive smoothed PTS deltas must stay very close to 20.0ms (absorbing +/-18ms raw jitter)
    assert float(np.max(np.abs(deltas - 20.0))) < 1.2, f"Smoothed PTS jitter too high: {deltas[:10]}"
