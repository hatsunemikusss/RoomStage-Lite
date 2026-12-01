"""Tests for RobustClockFilter, Acoustic-Network Anchor algebraic cancellation, and SyncCoordinator."""

import numpy as np
import pytest

from roomstage.sync.clock_filter import RobustClockFilter
from roomstage.sync.coordinator import SyncCoordinator


def test_clock_filter_rejects_wifi_jitter_spikes_and_tracks_drift():
    rng = np.random.default_rng(123)
    flt = RobustClockFilter(window_size=80)

    true_offset_0 = 50000.0
    true_drift_ppm = 45.0  # +45 ppm crystal drift
    base_uplink = 3.0
    base_downlink = 3.0

    # Simulate 30 seconds of 500ms pings with 25% severe Wi-Fi congestion spikes (30-120ms)
    for step in range(60):
        t0 = 1000.0 + step * 500.0
        true_offset = true_offset_0 + (true_drift_ppm * 1e-6) * (t0 - 1000.0)
        spike_u = rng.uniform(30.0, 120.0) if rng.random() < 0.25 else rng.uniform(0.0, 1.2)
        spike_d = rng.uniform(20.0, 90.0) if rng.random() < 0.25 else rng.uniform(0.0, 1.2)
        t1 = t0 + true_offset + base_uplink + spike_u
        t2 = t1 + 0.15
        t3 = t2 - true_offset + base_downlink + spike_d
        flt.observe(t0, t1, t2, t3)

    assert flt.ready is True
    test_client = 30500.0
    expected_host = test_client + true_offset_0 + (true_drift_ppm * 1e-6) * (test_client - 1000.0)
    est_host = flt.client_to_host_ms(test_client)
    assert abs(est_host - expected_host) < 1.2, f"Clock error too large: {est_host - expected_host:.3f}ms"
    assert abs(flt.drift_ppm - true_drift_ppm) < 20.0


@pytest.mark.parametrize("bt_hw_latency_ms", [25.0, 145.0, 260.0])
@pytest.mark.parametrize("wifi_asymmetry_ms", [-18.0, 0.0, 22.0])
def test_acoustic_anchor_cancels_hardware_and_wifi_asymmetry(
    bt_hw_latency_ms: float,
    wifi_asymmetry_ms: float,
):
    """Prove mathematically and numerically that Stage-1 Acoustic Anchor Δ_anchor cancels BOTH
    unobservable phone Bluetooth/DAC latency AND constant Wi-Fi uplink/downlink asymmetry!"""
    true_offset = 12345.0  # host_ms - client_ms
    uplink_ms = 25.0 + wifi_asymmetry_ms
    downlink_ms = 25.0 - wifi_asymmetry_ms
    # Note: NTP asymmetry bias δ = (u - d)/2 = wifi_asymmetry_ms

    flt = RobustClockFilter()
    for i in range(10):
        t0 = 100.0 + i * 200.0
        t1 = t0 + true_offset + uplink_ms
        t2 = t1 + 0.1
        t3 = t2 - true_offset + downlink_ms
        flt.observe(t0, t1, t2, t3)

    # --- Stage 1: Acoustic Calibration ---
    local_pc_hw_ms = 28.0
    emit_host_ms = 5000.0
    calib_buffer_ms = 20.0
    # Phone worklet receives & outputs sample 0 at true host time:
    phone_worklet_out_true_host = emit_host_ms + downlink_ms + calib_buffer_ms
    phone_worklet_out_client = phone_worklet_out_true_host - true_offset
    # Phone estimates its emit->worklet elapsed time using NTP clock (contaminated by δ!):
    phone_reported_calib_elapsed = flt.client_to_host_ms(phone_worklet_out_client) - emit_host_ms
    # Acoustic chirp actually hits reference mic at:
    phone_acoustic_arrival_ms = (phone_worklet_out_true_host + bt_hw_latency_ms) - emit_host_ms

    # Anchor offset equation:
    anchor_offset_ms = phone_acoustic_arrival_ms - phone_reported_calib_elapsed

    coord = SyncCoordinator(safety_margin_ms=60.0, min_target_ms=120.0)
    coord.apply_acoustic_calibration("pc_spk", "Realtek", "local", local_pc_hw_ms, 0.0, 28.0, 0.2, 0.98)
    coord.apply_acoustic_calibration("phone_1", "Phone", "phone", phone_acoustic_arrival_ms, anchor_offset_ms, 24.0, 0.4, 0.95)
    common_target = coord.recompute_common_target(force_immediate=True)

    # --- Stage 2: Normal Playback ---
    capture_host_ms = 9000.0
    # 1) Local PC speaker physical air arrival time:
    local_ring_delay = coord.get_local_target_delay_ms("pc_spk")
    pc_air_time = capture_host_ms + local_ring_delay + local_pc_hw_ms

    # 2) Phone AudioWorklet schedules sample so est_host_time == capture + T_common - anchor_offset
    params = coord.get_phone_sync_params("phone_1")
    target_est_host = capture_host_ms + params["commonTargetMs"] - params["anchorOffsetMs"]
    phone_play_client_ms = flt.host_to_client_ms(target_est_host)
    phone_play_true_host = phone_play_client_ms + true_offset
    phone_air_time = phone_play_true_host + bt_hw_latency_ms

    # Both devices must hit the airwaves at the EXACT same true host millisecond!
    inter_device_error_ms = abs(pc_air_time - phone_air_time)
    assert inter_device_error_ms < 0.25, f"Residual inter-device error {inter_device_error_ms:.3f}ms"
    assert abs(pc_air_time - (capture_host_ms + common_target)) < 0.25


@pytest.mark.parametrize("local_hw_ms", [28.0, 125.0])
@pytest.mark.parametrize("phone_hw_ms", [35.0, 185.0])
@pytest.mark.parametrize("wifi_asym_ms", [-15.0, 18.0])
@pytest.mark.parametrize("mic_lat_ms", [14.0, 32.0])
def test_unified_path_calibration_cancels_all_four_unknowns(
    local_hw_ms: float,
    phone_hw_ms: float,
    wifi_asym_ms: float,
    mic_lat_ms: float,
):
    """Prove unified-path calibration (D_calib = 220ms through live playout pipelines)
    cancels local WASAPI latency, phone DAC/BT latency, Wi-Fi asymmetry, AND mic latency
    with ZERO client ACK packets and 0.00ms residual inter-device error!"""
    D_calib = 220.0
    true_offset = 54321.0
    uplink = 22.0 + wifi_asym_ms
    downlink = 22.0 - wifi_asym_ms

    flt = RobustClockFilter()
    for i in range(12):
        t0 = 500.0 + i * 200.0
        t1 = t0 + true_offset + uplink
        t2 = t1 + 0.1
        t3 = t2 - true_offset + downlink
        flt.observe(t0, t1, t2, t3)

    # 1. Local speaker calibrated through live MasterTimelineRingBuffer at D_calib
    raw_local_meas = D_calib + local_hw_ms + mic_lat_ms
    excess_local = raw_local_meas - D_calib

    # 2. Phone calibrated through live AudioWorklet at commonTargetMs = D_calib, anchor = 0
    emit_host = 10000.0
    phone_play_client = flt.host_to_client_ms(emit_host + D_calib)
    phone_play_true_host = phone_play_client + true_offset
    raw_phone_meas = (phone_play_true_host + phone_hw_ms + mic_lat_ms) - emit_host
    excess_phone = raw_phone_meas - D_calib

    # 3. Subtract shared mic baseline estimate equally from all devices
    mic_baseline = min(15.0, max(0.0, min(excess_local, excess_phone) - 10.0))
    local_eff = max(5.0, excess_local - mic_baseline)
    phone_anchor = excess_phone - mic_baseline
    phone_eff = max(40.0, phone_anchor + 80.0)

    coord = SyncCoordinator(safety_margin_ms=60.0, min_target_ms=120.0)
    coord.apply_acoustic_calibration("pc", "Realtek", "local", local_eff, 0.0, 40.0, 0.3, 0.98)
    coord.apply_acoustic_calibration("phone", "iPhone", "phone", phone_eff, phone_anchor, 38.0, 0.4, 0.96)
    coord.recompute_common_target(force_immediate=True)

    # 4. Real music playback at T0 = 20000.0
    T0 = 20000.0
    pc_air = T0 + coord.get_local_target_delay_ms("pc") + local_hw_ms
    params = coord.get_phone_sync_params("phone")
    phone_sched_client = flt.host_to_client_ms(T0 + params["commonTargetMs"] - params["anchorOffsetMs"])
    phone_air = (phone_sched_client + true_offset) + phone_hw_ms

    assert abs(pc_air - phone_air) < 0.05, f"Residual sync error: {pc_air - phone_air:.4f}ms"


def test_coordinator_route_change_flags_recalibration():
    coord = SyncCoordinator(safety_margin_ms=60.0)
    coord.apply_acoustic_calibration("phone_a", "iPhone", "phone", 130.0, 80.0, 22.0, 0.5, 0.9)
    coord.update_phone_telemetry(
        device_id="phone_a",
        live_error_ms=1.1,
        rate_ppm=12.0,
        buffer_headroom_ms=140.0,
        clock_rtt_ms=6.0,
        clock_jitter_ms=2.0,
        clock_drift_ppm=10.0,
        underrun_count=0,
        resync_count=0,
        route_changed=True,
    )
    snap = coord.snapshot()
    dev = snap["devices"][0]
    assert dev["route_changed_warning"] is True
    assert dev["recalibrate_recommended"] is True
    assert "重校" in dev["health"]
