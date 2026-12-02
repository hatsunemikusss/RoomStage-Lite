"""Integration tests for FastAPI routes, TLS certificate generation, and WebSocket signaling protocol."""

from pathlib import Path

import pytest
from cryptography import x509
from fastapi.testclient import TestClient

from roomstage.config import RoomStageConfig
from roomstage.engine import RoomStageEngine
from roomstage.network.server import create_app
from roomstage.network.tls import ensure_lan_certificates


def test_tls_certificate_generation_contains_lan_san(tmp_path: Path):
    ca_crt, srv_crt, srv_key = ensure_lan_certificates(
        lan_ips=["192.168.1.88"],
        mdns_hostname="roomstage-test",
        cert_dir=tmp_path,
    )
    assert ca_crt.exists() and srv_crt.exists() and srv_key.exists()

    cert = x509.load_pem_x509_certificate(srv_crt.read_bytes())
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    dns_names = san.get_values_for_type(x509.DNSName)
    ip_addrs = [str(ip) for ip in san.get_values_for_type(x509.IPAddress)]
    assert "roomstage-test.local" in dns_names
    assert "192.168.1.88" in ip_addrs
    assert "127.0.0.1" in ip_addrs


def test_http_routes_and_websocket_phone_protocol(tmp_path: Path):
    cfg = RoomStageConfig(join_token="a" * 64)
    engine = RoomStageEngine(config=cfg)
    engine.ca_cert_path, engine.server_cert_path, engine.server_key_path = ensure_lan_certificates(
        ["127.0.0.1"], cert_dir=tmp_path
    )
    app = create_app(engine, allow_dashboard_remote=True)

    with TestClient(app) as client:
        # 1. Static client & dashboard HTML + CA cert download
        assert client.get("/").status_code == 200
        assert client.get("/dashboard").status_code == 200
        assert client.get("/ca.crt").status_code == 200
        assert client.get("/client/audio-worklet.js").status_code == 200
        assert client.get("/api/state").status_code == 200

        # 2. Invalid token rejected with 1008
        with pytest.raises(Exception):
            with client.websocket_connect("/ws/client") as ws_bad:
                ws_bad.send_json({"type": "hello", "token": "wrong"})
                ws_bad.receive_json()

        # 3. Valid phone join -> welcome -> ping/pong -> telemetry
        with client.websocket_connect("/ws/client") as ws:
            ws.send_json(
                {
                    "type": "hello",
                    "token": cfg.join_token,
                    "clientId": "phone_test_01",
                    "name": "Test Phone",
                    "micCapable": True,
                    "hasWorklet": True,
                    "secureContext": True,
                }
            )
            # Drain initial sync-params / volume / welcome messages
            msgs = []
            for _ in range(3):
                msgs.append(ws.receive_json())
            welcome = next((m for m in msgs if m.get("type") == "welcome"), None)
            assert welcome is not None
            assert welcome["clientId"] == "phone_test_01"

            ws.send_json({"type": "ping", "t0": 100.0})
            pong = ws.receive_json()
            assert pong["type"] == "pong"
            assert pong["t0"] == 100.0
            assert pong["t2"] >= pong["t1"]

            # Test remote phone volume & mute control from dashboard API
            rv = client.post("/api/phone-volume", json={"device_id": "phone_test_01", "volume": 0.65, "muted": True})
            assert rv.status_code == 200
            vol_msg = ws.receive_json()
            assert vol_msg == {"type": "volume", "volume": 0.65, "muted": True}

            # Test device rename API
            rr = client.post("/api/device/rename", json={"device_id": "phone_test_01", "name": "客厅 iPhone 17"})
            assert rr.status_code == 200
            assert rr.json()["name"] == "客厅 iPhone 17"

            ws.send_json(
                {
                    "type": "telemetry",
                    "liveErrorMs": 1.2,
                    "ratePpm": 15.0,
                    "bufferHeadroomMs": 120.0,
                    "clockRttMs": 5.5,
                    "clockJitterMs": 1.8,
                    "clockDriftPpm": 12.0,
                    "underrunCount": 0,
                    "resyncCount": 0,
                    "audioState": "running",
                }
            )
            st = client.get("/api/state").json()
            assert len(st["phones"]) == 1
            assert st["phones"][0]["client_id"] == "phone_test_01"
            assert st["phones"][0]["name"] == "客厅 iPhone 17"
            assert st["phones"][0]["volume"] == 0.65
            assert st["phones"][0]["muted"] is True
            assert st["phones"][0]["audio_state"] == "running"

            # Test phone global master volume control -> echoed to all phones & persisted in config
            ws.send_json({"type": "set-master-volume", "volume": 0.72, "muted": False})
            mv_msg = ws.receive_json()
            assert mv_msg == {"type": "master-volume", "volume": 0.72, "muted": False}
            assert abs(engine.config.master_volume - 0.72) < 1e-6
            assert engine.config.master_muted is False

            # Test dashboard REST global master volume -> pushes to connected phone too
            rmv = client.post("/api/master-volume", json={"volume": 0.85, "muted": True})
            assert rmv.status_code == 200
            mv_msg2 = ws.receive_json()
            assert mv_msg2 == {"type": "master-volume", "volume": 0.85, "muted": True}

            # Test spatial playback mode & role assignment -> pushed over WS to connected phone
            assert welcome["spatial"]["mode"] == "whole_home"
            rs_mode = client.post("/api/spatial/mode", json={"mode": "multi_stereo"})
            assert rs_mode.status_code == 200 and rs_mode.json()["ok"] is True
            sp_msg1 = ws.receive_json()
            assert sp_msg1["type"] == "spatial-config" and sp_msg1["mode"] == "multi_stereo"

            rs_role = client.post("/api/spatial/role", json={"device_id": "phone_test_01", "role": "SUB"})
            assert rs_role.status_code == 200
            sp_msg2 = ws.receive_json()
            assert sp_msg2["type"] == "spatial-config" and sp_msg2["role"] == "SUB" and sp_msg2["hasSub"] is True

            rs_xover = client.post("/api/spatial/crossover", json={"crossover_hz": 140.0, "satellite_hpf": False})
            assert rs_xover.status_code == 200
            sp_msg3 = ws.receive_json()
            assert sp_msg3["type"] == "spatial-config" and sp_msg3["crossoverHz"] == 140.0 and sp_msg3["satelliteHpf"] is False

            # Test role swap L <-> R
            client.post("/api/spatial/role", json={"device_id": "phone_test_01", "role": "L"})
            assert ws.receive_json()["role"] == "L"
            client.post("/api/spatial/swap-lr")
            assert ws.receive_json()["role"] == "R"

            # Test per-device loudness calibration (dB) -> pushed over WS & resettable
            rl = client.post("/api/spatial/loudness", json={"device_id": "phone_test_01", "db": -3.5})
            assert rl.status_code == 200 and rl.json()["db"] == -3.5
            lt_msg = ws.receive_json()
            assert lt_msg == {"type": "loudness-trim", "db": -3.5}
            rl_reset = client.post("/api/spatial/loudness/reset")
            assert rl_reset.status_code == 200
            assert ws.receive_json() == {"type": "loudness-trim", "db": 0.0}


def test_single_device_client_log_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import json
    from roomstage import logging_utils

    monkeypatch.setattr(logging_utils, "get_app_data_dir", lambda: tmp_path)
    tel_path = logging_utils.get_telemetry_log_path()
    tel_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "ts": 1700000001.25,
                        "common_target_ms": 200.0,
                        "devices": [
                            {"id": "phone_aaa", "err_ms": 1.25, "rate_ppm": -10.0, "headroom_ms": 180, "rtt_ms": 4.0, "jitter_ms": 0.5, "drift_ppm": 8.0, "underruns": 0, "resyncs": 0, "health": "synced"},
                            {"id": "phone_bbb", "err_ms": 24.5, "rate_ppm": 120.0, "headroom_ms": 60, "rtt_ms": 18.0, "jitter_ms": 5.0, "drift_ppm": -30.0, "underruns": 2, "resyncs": 1, "health": "drifting"},
                        ],
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    cfg = RoomStageConfig(join_token="b" * 64)
    engine = RoomStageEngine(config=cfg)
    app = create_app(engine, allow_dashboard_remote=True)

    with TestClient(app) as client:
        # Bad token rejected
        assert client.get("/api/client/device-telemetry", params={"token": "bad", "client_id": "phone_aaa"}).status_code == 403
        assert client.post("/api/client/upload-log", json={"token": "bad", "client_id": "phone_aaa", "content": "hi"}).status_code == 403

        # Filtered strictly to phone_aaa (must not leak phone_bbb's +24.50ms error)
        r = client.get("/api/client/device-telemetry", params={"token": cfg.join_token, "client_id": "phone_aaa"})
        assert r.status_code == 200
        lines = r.json()["lines"]
        assert len(lines) == 1
        assert "err=+1.25ms" in lines[0]
        assert "24.50" not in lines[0]

        # Upload single-device log to PC logs directory
        up = client.post(
            "/api/client/upload-log",
            json={
                "token": cfg.join_token,
                "client_id": "phone_aaa",
                "device_name": "iPhone 16 Pro",
                "content": "ROOMSTAGE LITE SINGLE-DEVICE DIAGNOSTIC LOG\nerr=+1.25ms\n",
            },
        )
        assert up.status_code == 200
        data = up.json()
        assert data["ok"] is True
        saved_file = logging_utils.get_logs_dir() / data["filename"]
        assert saved_file.exists()
        assert "err=+1.25ms" in saved_file.read_text(encoding="utf-8")


def test_session_log_overwrite_and_save_as_formats(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import json
    import logging
    import zipfile
    from roomstage import logging_utils

    monkeypatch.setattr(logging_utils, "get_app_data_dir", lambda: tmp_path)
    app_log = logging_utils.get_app_log_path()
    tel_log = logging_utils.get_telemetry_log_path()
    app_log.write_text("OLD_SESSION_ENTRY\n", encoding="utf-8")
    tel_log.write_text('{"old": true}\n', encoding="utf-8")

    # Reset and initialize with overwrite=True -> old session content must be replaced
    logging_utils._INITIALIZED = False
    try:
        logging_utils.setup_logging(logging.INFO, overwrite=True)
        logging.getLogger("roomstage.test_overwrite").info("NEW_SESSION_ENTRY")
        logging_utils.write_telemetry_record({"new_session": True})
        logging_utils.flush_logging()

        app_text = app_log.read_text(encoding="utf-8")
        tel_text = tel_log.read_text(encoding="utf-8")
        assert "OLD_SESSION_ENTRY" not in app_text
        assert "NEW_SESSION_ENTRY" in app_text
        assert '"old": true' not in tel_text
        assert '"new_session": true' in tel_text

        cfg = RoomStageConfig(join_token="c" * 64)
        engine = RoomStageEngine(config=cfg)
        app = create_app(engine, allow_dashboard_remote=True)

        with TestClient(app) as client:
            # 1. Browser mode fallback (no save_dialog_callback)
            r_fb = client.post("/api/logs/save-as")
            assert r_fb.status_code == 200
            assert r_fb.json()["use_browser_download"] is True

            r_dl = client.get("/api/logs/download")
            assert r_dl.status_code == 200
            assert "attachment;" in r_dl.headers["content-disposition"]
            assert "NEW_SESSION_ENTRY" in r_dl.text

            # 2. Desktop Save-As cancelled
            engine.save_dialog_callback = lambda _name: None
            r_cancel = client.post("/api/logs/save-as")
            assert r_cancel.status_code == 200
            assert r_cancel.json()["cancelled"] is True

            # 3. Desktop Save-As (.log, .zip, .json)
            out_log = tmp_path / "export" / "saved.log"
            engine.save_dialog_callback = lambda _name: str(out_log)
            r_log = client.post("/api/logs/save-as")
            assert r_log.status_code == 200 and r_log.json()["ok"] is True
            assert "NEW_SESSION_ENTRY" in out_log.read_text(encoding="utf-8")

            out_zip = tmp_path / "export" / "saved.zip"
            engine.save_dialog_callback = lambda _name: str(out_zip)
            r_zip = client.post("/api/logs/save-as")
            assert r_zip.status_code == 200 and r_zip.json()["ok"] is True
            with zipfile.ZipFile(out_zip, "r") as zf:
                names = set(zf.namelist())
                assert {"roomstage.log", "roomstage-telemetry.jsonl", "diagnostics.json"} <= names

            out_json = tmp_path / "export" / "saved.json"
            engine.save_dialog_callback = lambda _name: str(out_json)
            r_json = client.post("/api/logs/save-as")
            assert r_json.status_code == 200 and r_json.json()["ok"] is True
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            assert any("NEW_SESSION_ENTRY" in line for line in parsed["app_log"])
    finally:
        for logger_name in ("", "roomstage.telemetry"):
            lg = logging.getLogger(logger_name)
            for h in list(lg.handlers):
                if getattr(h, "baseFilename", "").startswith(str(tmp_path)):
                    h.close()
                    lg.removeHandler(h)
        logging_utils._INITIALIZED = False


def test_vbcable_detection_and_download_endpoint(monkeypatch):
    from roomstage.audio.devices import AudioEndpointInfo
    from roomstage.config import RoomStageConfig
    from roomstage.engine import VBCABLE_DOWNLOAD_URL, RoomStageEngine
    from roomstage.network import server as server_mod
    from roomstage.network.server import create_app

    cfg = RoomStageConfig(join_token="d" * 64)
    engine = RoomStageEngine(config=cfg)
    engine._devices_cache = {
        "render": [
            AudioEndpointInfo(
                id="render_spk",
                index=1,
                name="Speakers (Realtek Audio)",
                kind="render",
                channels=2,
                default_sample_rate=48000,
                is_default=True,
                is_virtual_cable=False,
            )
        ],
        "capture": [],
        "microphones": [],
    }
    assert engine.is_vbcable_installed() is False

    app = create_app(engine, allow_dashboard_remote=True)
    opened_urls = []
    monkeypatch.setattr(server_mod.webbrowser, "open", lambda url: opened_urls.append(url) or True)

    with TestClient(app) as client:
        st1 = client.get("/api/state").json()
        assert st1["hardware"]["vbcable_installed"] is False
        assert st1["hardware"]["vbcable_download_url"] == VBCABLE_DOWNLOAD_URL

        r_open = client.post("/api/open-vbcable-page")
        assert r_open.status_code == 200
        assert r_open.json() == {"ok": True, "url": VBCABLE_DOWNLOAD_URL}
        assert opened_urls == [VBCABLE_DOWNLOAD_URL]

        # Simulate VB-CABLE now installed
        engine._devices_cache["render"].append(
            AudioEndpointInfo(
                id="render_vbc",
                index=2,
                name="CABLE Input (VB-Audio Virtual Cable)",
                kind="render",
                channels=2,
                default_sample_rate=48000,
                is_default=False,
                is_virtual_cable=True,
            )
        )
        assert engine.is_vbcable_installed() is True
        st2 = client.get("/api/state").json()
        assert st2["hardware"]["vbcable_installed"] is True


def test_calibration_mute_suspends_capture_timeline_and_callbacks():
    import numpy as np
    from roomstage.audio.capture import AudioCaptureEngine
    from roomstage.audio.timeline import MasterTimelineRingBuffer
    from roomstage.config import CHANNELS, FRAME_SAMPLES

    timeline = MasterTimelineRingBuffer(sample_rate=48000, capacity_seconds=4.0)
    cap = AudioCaptureEngine(timeline)
    received = []
    cap.add_frame_callback(lambda frame, idx, pts, seq: received.append((idx, pts, seq)))

    frame = np.full((FRAME_SAMPLES, CHANNELS), 0.25, dtype=np.float32)

    # Normal capture writes to timeline & invokes callbacks
    cap._emit_frame(frame, 1000.0)
    assert timeline.write_pos == FRAME_SAMPLES
    assert len(received) == 1

    # During calibration mute, capture MUST NOT touch timeline or phone callbacks (prevents dual-writer buzzing)
    cap.set_calibration_mute(True)
    cap._emit_frame(frame, 1020.0)
    cap._emit_frame(frame, 1040.0)
    assert timeline.write_pos == FRAME_SAMPLES
    assert len(received) == 1

    # Resuming restores capture writes
    cap.set_calibration_mute(False)
    cap._emit_frame(frame, 1060.0)
    assert timeline.write_pos == 2 * FRAME_SAMPLES
    assert len(received) == 2


def test_show_window_endpoint():
    from roomstage.config import RoomStageConfig
    from roomstage.engine import RoomStageEngine
    from roomstage.network.server import create_app

    engine = RoomStageEngine(config=RoomStageConfig(join_token="e" * 64))
    called = []
    engine.show_window_callback = lambda: called.append(True)
    app = create_app(engine, allow_dashboard_remote=True)

    with TestClient(app) as client:
        r = client.post("/api/show-window")
        assert r.status_code == 200
        assert r.json() == {"ok": True}
        assert called == [True]
