"""Tests for multi-device spatial channel matrix, LR24 crossover phase coherence, and smart presets."""

from __future__ import annotations

import numpy as np

from roomstage.audio.spatial_dsp import (
    SpatialChannelProcessor,
    compute_preset_roles,
    has_subwoofer,
    swap_left_right_roles,
)


def _sine(freq_hz: float, duration_s: float = 0.6, sr: int = 48000) -> np.ndarray:
    t = np.arange(int(sr * duration_s), dtype=np.float32) / float(sr)
    return (0.5 * np.sin(2.0 * np.pi * freq_hz * t)).astype(np.float32)


def test_left_right_channel_isolation_and_dual_driver_output():
    sr = 48000
    left_sig = _sine(440.0, 0.3, sr)
    right_sig = _sine(1000.0, 0.3, sr)
    stereo = np.column_stack((left_sig, right_sig))

    proc_l = SpatialChannelProcessor(sample_rate=sr)
    proc_l.configure(mode="multi_stereo", role="L", has_sub=False)
    out_l = proc_l.process(stereo)
    # Skip initial 10ms crossfade
    steady = slice(int(sr * 0.02), None)
    assert np.allclose(out_l[steady, 0], out_l[steady, 1], atol=1e-6)
    assert np.max(np.abs(out_l[steady, 0] - left_sig[steady])) < 1e-5

    # Pure right signal should produce zero on L device
    only_right = np.column_stack((np.zeros_like(left_sig), right_sig))
    out_l_silent = proc_l.process(only_right)
    assert float(np.max(np.abs(out_l_silent))) < 1e-6

    proc_r = SpatialChannelProcessor(sample_rate=sr)
    proc_r.configure(mode="multi_stereo", role="R", has_sub=False)
    out_r = proc_r.process(stereo)
    assert np.allclose(out_r[steady, 0], out_r[steady, 1], atol=1e-6)
    assert np.max(np.abs(out_r[steady, 0] - right_sig[steady])) < 1e-5


def test_lr24_subwoofer_filter_and_phase_coherent_summation():
    sr = 48000
    fc = 120.0
    steady = slice(int(sr * 0.15), None)

    # 1. Verify SUB passes 55Hz cleanly and strongly attenuates 1000Hz
    sub = SpatialChannelProcessor(sample_rate=sr)
    sub.configure(mode="multi_stereo", role="SUB", has_sub=True, crossover_hz=fc, satellite_hpf=True)

    low_sig = _sine(55.0, 0.5, sr)
    low_out = sub.process(np.column_stack((low_sig, low_sig)))[steady, 0]
    low_gain_db = 20.0 * np.log10((np.sqrt(np.mean(low_out**2)) + 1e-12) / np.sqrt(np.mean(low_sig[steady] ** 2)))
    assert low_gain_db > -1.0, f"55Hz should pass SUB cleanly, got {low_gain_db:.2f} dB"

    sub.reset_state()
    high_sig = _sine(1000.0, 0.5, sr)
    high_out = sub.process(np.column_stack((high_sig, high_sig)))[steady, 0]
    high_gain_db = 20.0 * np.log10((np.sqrt(np.mean(high_out**2)) + 1e-12) / np.sqrt(np.mean(high_sig[steady] ** 2)))
    assert high_gain_db < -35.0, f"1000Hz should be strongly attenuated on SUB, got {high_gain_db:.2f} dB"

    # 2. Verify LR24 LPF + LR24 HPF sum in-phase to flat 0 dB at the crossover frequency (120Hz)!
    sub2 = SpatialChannelProcessor(sample_rate=sr)
    sub2.configure(mode="multi_stereo", role="SUB", has_sub=True, crossover_hz=fc, satellite_hpf=True)
    sat = SpatialChannelProcessor(sample_rate=sr)
    sat.configure(mode="multi_stereo", role="L", has_sub=True, crossover_hz=fc, satellite_hpf=True)

    fc_sig = _sine(fc, 0.6, sr)
    stereo_fc = np.column_stack((fc_sig, fc_sig))
    out_sub = sub2.process(stereo_fc)[steady, 0]
    out_sat = sat.process(stereo_fc)[steady, 0]
    summed = out_sub + out_sat

    rms_in = float(np.sqrt(np.mean(fc_sig[steady] ** 2)))
    rms_sum = float(np.sqrt(np.mean(summed**2)))
    sum_db = 20.0 * np.log10(rms_sum / rms_in)
    assert abs(sum_db) < 0.25, f"LR24 LPF+HPF must sum flat (0 dB) at crossover {fc}Hz, got {sum_db:+.2f} dB"


def test_smart_presets_and_swap_lr():
    devs_2 = [
        {"device_id": "d1", "device_name": "iPhone A", "device_type": "phone"},
        {"device_id": "d2", "device_name": "iPhone B", "device_type": "phone"},
    ]
    r2 = compute_preset_roles(devs_2, "auto")
    assert r2 == {"d1": "L", "d2": "R"}
    assert swap_left_right_roles(r2) == {"d1": "R", "d2": "L"}

    # 3 devices: Bluetooth speaker / PC speaker should automatically be chosen as SUB!
    devs_3 = [
        {"device_id": "p1", "device_name": "iPhone 16 Pro", "device_type": "phone"},
        {"device_id": "bt1", "device_name": "耳机 (小爱音箱-2623)", "device_type": "local"},
        {"device_id": "p2", "device_name": "iPhone 14", "device_type": "phone"},
    ]
    r3 = compute_preset_roles(devs_3, "auto")
    assert r3["bt1"] == "SUB"
    assert {r3["p1"], r3["p2"]} == {"L", "R"}
    assert has_subwoofer(r3.values())

    # 4 devices -> 4.0 Surround
    devs_4 = devs_3 + [{"device_id": "pc1", "device_name": "扬声器 (Realtek)", "device_type": "local"}]
    r4 = compute_preset_roles(devs_4, "surround_4_0")
    assert set(r4.values()) == {"L", "R", "SL", "SR"}
    r4_swapped = swap_left_right_roles(r4)
    assert r4_swapped["p1"] == "R" and r4_swapped["pc1"] == "SL"

    # 6 devices -> 5.1 Cinema
    devs_6 = devs_4 + [
        {"device_id": "p3", "device_name": "iPad", "device_type": "phone"},
        {"device_id": "p4", "device_name": "Pixel", "device_type": "phone"},
    ]
    r6 = compute_preset_roles(devs_6, "cinema_5_1")
    assert set(r6.values()) == {"L", "R", "C", "SL", "SR", "SUB"}
    assert r6["bt1"] == "SUB"


def test_spatial_test_signals_isolate_channels_and_subwoofer():
    from roomstage.engine import RoomStageEngine

    # Left test clip has zero right energy; right test clip has zero left energy
    tag_l, clip_l = RoomStageEngine._build_spatial_test_segment("left")
    tag_r, clip_r = RoomStageEngine._build_spatial_test_segment("right")
    assert tag_l == "L" and float(np.max(np.abs(clip_l[:, 1]))) == 0.0 and float(np.max(np.abs(clip_l[:, 0]))) > 0.2
    assert tag_r == "R" and float(np.max(np.abs(clip_r[:, 0]))) == 0.0 and float(np.max(np.abs(clip_r[:, 1]))) > 0.2

    # Bass test clip (60/75Hz) strongly drives SUB while HPF satellite stays >= 12 dB quieter
    tag_b, clip_b = RoomStageEngine._build_spatial_test_segment("bass")
    assert tag_b == "SUB"
    sub = SpatialChannelProcessor(sample_rate=48000)
    sub.configure(mode="multi_stereo", role="SUB", has_sub=True, crossover_hz=120.0, satellite_hpf=True)
    sat = SpatialChannelProcessor(sample_rate=48000)
    sat.configure(mode="multi_stereo", role="L", has_sub=True, crossover_hz=120.0, satellite_hpf=True)
    sub_rms = float(np.sqrt(np.mean(sub.process(clip_b)[4800:, 0] ** 2)))
    sat_rms = float(np.sqrt(np.mean(sat.process(clip_b)[4800:, 0] ** 2)))
    assert 20.0 * np.log10((sub_rms + 1e-12) / (sat_rms + 1e-12)) > 12.0

    # Surround anti-phase test clip cancels completely on C and SUB (L + R == 0)
    tag_s, clip_s = RoomStageEngine._build_spatial_test_segment("surround")
    assert tag_s == "SL_SR"
    assert float(np.max(np.abs(clip_s[:, 0] + clip_s[:, 1]))) < 1e-6

    # Band-limited pink noise for L/R loudness matching must have identical RMS & zero crosstalk
    _, p_l = RoomStageEngine._build_spatial_test_segment("pink_left")
    _, p_r = RoomStageEngine._build_spatial_test_segment("pink_right")
    rms_pl = float(np.sqrt(np.mean(p_l[:, 0] ** 2)))
    rms_pr = float(np.sqrt(np.mean(p_r[:, 1] ** 2)))
    assert abs(rms_pl - rms_pr) < 1e-6 and rms_pl > 0.15
    assert float(np.max(np.abs(p_l[:, 1]))) == 0.0 and float(np.max(np.abs(p_r[:, 0]))) == 0.0
