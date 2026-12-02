"""FastAPI HTTP/HTTPS + WebSocket server for RoomStage Lite desktop dashboard and mobile clients."""

from __future__ import annotations

import asyncio
import logging
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from roomstage.config import FRAME_MS, SAMPLE_RATE
from roomstage.engine import VBCABLE_DOWNLOAD_URL, RoomStageEngine
from roomstage.logging_utils import (
    build_session_log_text,
    get_app_log_path,
    get_logs_dir,
    get_telemetry_log_path,
    read_device_telemetry_logs,
    read_recent_app_logs,
    save_client_device_log,
    save_session_log_archive,
)
from roomstage.resources import get_web_root

logger = logging.getLogger(__name__)

WEB_ROOT = get_web_root()
CLIENT_DIR = WEB_ROOT / "client"
DASHBOARD_DIR = WEB_ROOT / "dashboard"


class LocalOutputsUpdate(BaseModel):
    device_ids: List[str]


class VolumeUpdate(BaseModel):
    device_id: str
    volume: float
    muted: Optional[bool] = None


class TrimUpdate(BaseModel):
    device_id: str
    trim_ms: float


class SettingsUpdate(BaseModel):
    safety_margin_ms: Optional[float] = None
    codec: Optional[str] = None
    auto_route_vbcable: Optional[bool] = None
    preferred_capture_device: Optional[str] = None
    preferred_mic_device: Optional[str] = None
    selected_lan_ip: Optional[str] = None


class CalibrationRequest(BaseModel):
    mic_mode: str = "local"
    mic_device_id: Optional[str] = None
    bursts_per_device: int = 3
    target_device_ids: Optional[List[str]] = None


class RenameDeviceRequest(BaseModel):
    device_id: str
    name: str


class DeviceActionRequest(BaseModel):
    device_id: str


class MasterVolumeUpdate(BaseModel):
    volume: float
    muted: Optional[bool] = None


class MediaControlRequest(BaseModel):
    action: str


class SpatialModeRequest(BaseModel):
    mode: str
    preset: Optional[str] = None


class SpatialPresetRequest(BaseModel):
    preset: str


class SpatialRoleRequest(BaseModel):
    device_id: str
    role: str


class SpatialCrossoverRequest(BaseModel):
    crossover_hz: Optional[float] = None
    satellite_hpf: Optional[bool] = None


class SpatialTestRequest(BaseModel):
    test_type: str = "sweep"


class SpatialLoudnessRequest(BaseModel):
    device_id: str
    db: float


class ClientLogUploadRequest(BaseModel):
    token: str
    client_id: str
    device_name: str = ""
    content: str


def _is_loopback_client(request: Request | WebSocket) -> bool:
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1", "localhost", "testclient")


def create_app(engine: RoomStageEngine, allow_dashboard_remote: bool = False) -> FastAPI:
    app = FastAPI(title="RoomStage Lite", version="1.0.0")

    if CLIENT_DIR.exists():
        app.mount("/client", StaticFiles(directory=str(CLIENT_DIR)), name="client")
    if DASHBOARD_DIR.exists():
        app.mount("/dashboard-static", StaticFiles(directory=str(DASHBOARD_DIR)), name="dashboard-static")

    @app.get("/", response_class=HTMLResponse)
    async def phone_index():
        return FileResponse(CLIENT_DIR / "index.html")

    @app.get("/dashboard", response_class=HTMLResponse)
    async def dashboard_index(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Dashboard is localhost-only")
        return FileResponse(DASHBOARD_DIR / "index.html")

    @app.get("/ca.crt")
    async def download_ca_cert():
        if engine.ca_cert_path and engine.ca_cert_path.exists():
            return FileResponse(
                engine.ca_cert_path,
                media_type="application/x-x509-ca-cert",
                filename="RoomStage Lite-Local-CA.crt",
            )
        raise HTTPException(status_code=404, detail="CA certificate not generated yet")

    @app.get("/api/state")
    async def api_state(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(engine.build_dashboard_state())

    @app.post("/api/refresh")
    async def api_refresh(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        engine.refresh_hardware()
        return JSONResponse(engine.build_dashboard_state())

    @app.post("/api/open-vbcable-page")
    async def api_open_vbcable_page(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        try:
            opened = bool(webbrowser.open(VBCABLE_DOWNLOAD_URL))
        except Exception:
            opened = False
        return JSONResponse({"ok": opened, "url": VBCABLE_DOWNLOAD_URL})

    @app.post("/api/show-window")
    async def api_show_window(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        cb = engine.show_window_callback
        if cb is not None:
            try:
                cb()
                return JSONResponse({"ok": True})
            except Exception:
                pass
        return JSONResponse({"ok": False})

    @app.post("/api/broadcast/start")
    async def api_start(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.start_broadcast())

    @app.post("/api/broadcast/stop")
    async def api_stop(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.stop_broadcast())

    @app.post("/api/local-outputs")
    async def api_local_outputs(body: LocalOutputsUpdate, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.update_local_outputs(body.device_ids))

    @app.post("/api/local-volume")
    async def api_local_volume(body: VolumeUpdate, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        await engine.set_local_volume(body.device_id, body.volume, body.muted)
        return JSONResponse({"ok": True})

    @app.post("/api/phone-volume")
    async def api_phone_volume(body: VolumeUpdate, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.set_phone_volume(body.device_id, body.volume, body.muted))

    @app.post("/api/master-volume")
    async def api_master_volume(body: MasterVolumeUpdate, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.set_master_volume(body.volume, body.muted))

    @app.post("/api/media-control")
    async def api_media_control(body: MediaControlRequest, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.control_media(body.action))

    @app.post("/api/spatial/mode")
    async def api_spatial_mode(body: SpatialModeRequest, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.set_playback_mode(body.mode, body.preset))

    @app.post("/api/spatial/preset")
    async def api_spatial_preset(body: SpatialPresetRequest, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.apply_spatial_preset(body.preset))

    @app.post("/api/spatial/role")
    async def api_spatial_role(body: SpatialRoleRequest, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.set_device_role(body.device_id, body.role))

    @app.post("/api/spatial/swap-lr")
    async def api_spatial_swap_lr(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.swap_stereo_channels())

    @app.post("/api/spatial/crossover")
    async def api_spatial_crossover(body: SpatialCrossoverRequest, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.set_spatial_crossover(body.crossover_hz, body.satellite_hpf))

    @app.post("/api/spatial/test")
    async def api_spatial_test(body: SpatialTestRequest, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.play_spatial_channel_test(body.test_type))

    @app.post("/api/spatial/test/stop")
    async def api_spatial_test_stop(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.stop_spatial_channel_test())

    @app.post("/api/spatial/loudness")
    async def api_spatial_loudness(body: SpatialLoudnessRequest, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.set_device_loudness_db(body.device_id, body.db))

    @app.post("/api/spatial/loudness/reset")
    async def api_spatial_loudness_reset(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.reset_all_loudness_db())

    @app.post("/api/device/rename")
    async def api_rename_device(body: RenameDeviceRequest, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.rename_device(body.device_id, body.name))

    @app.post("/api/device/disconnect")
    async def api_disconnect_device(body: DeviceActionRequest, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.disconnect_phone(body.device_id))

    @app.post("/api/device/test-tone")
    async def api_device_test_tone(body: DeviceActionRequest, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.play_device_test_tone(body.device_id))

    @app.post("/api/trim")
    async def api_trim(body: TrimUpdate, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        await engine.set_device_trim(body.device_id, body.trim_ms)
        return JSONResponse({"ok": True})

    @app.post("/api/settings")
    async def api_settings(body: SettingsUpdate, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        if body.safety_margin_ms is not None:
            engine.config.safety_margin_ms = float(max(20.0, min(300.0, body.safety_margin_ms)))
            engine.coordinator.set_safety_margin(engine.config.safety_margin_ms)
        if body.codec in ("pcm16", "adpcm"):
            engine.config.codec = body.codec
        if body.auto_route_vbcable is not None:
            engine.config.auto_route_vbcable = body.auto_route_vbcable
        if body.preferred_capture_device is not None:
            engine.config.preferred_capture_device = body.preferred_capture_device
        if body.preferred_mic_device is not None:
            engine.config.preferred_mic_device = body.preferred_mic_device
        if body.selected_lan_ip is not None:
            engine.config.selected_lan_ip = body.selected_lan_ip
        engine.config.save()
        await engine._broadcast_dashboard_state()
        return JSONResponse({"ok": True, "state": engine.build_dashboard_state()})

    @app.post("/api/calibrate/start")
    async def api_calibrate_start(body: CalibrationRequest, request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(
            await engine.start_acoustic_calibration(
                mic_mode=body.mic_mode,
                mic_device_id=body.mic_device_id,
                bursts_per_device=body.bursts_per_device,
                target_device_ids=body.target_device_ids,
            )
        )

    @app.post("/api/calibrate/cancel")
    async def api_calibrate_cancel(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        await engine.calibrator.cancel()
        return JSONResponse({"ok": True})

    @app.post("/api/calibrate/verify-clicks")
    async def api_verify_clicks(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(await engine.play_verification_clicks())

    @app.get("/api/diagnostics")
    async def api_diagnostics(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(engine.build_dashboard_state())

    @app.get("/api/logs")
    async def api_logs(request: Request, lines: int = 160):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        return JSONResponse(
            {
                "logs_dir": str(get_logs_dir()),
                "app_log": str(get_app_log_path()),
                "telemetry_log": str(get_telemetry_log_path()),
                "content": read_recent_app_logs(max_lines=max(20, min(1000, lines))),
            }
        )

    @app.post("/api/logs/open-folder")
    async def api_open_logs_folder(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        import os

        logs_dir = get_logs_dir()
        try:
            os.startfile(str(logs_dir))
            return JSONResponse({"ok": True, "path": str(logs_dir)})
        except Exception as exc:
            return JSONResponse({"ok": False, "message": str(exc), "path": str(logs_dir)})

    @app.post("/api/logs/save-as")
    async def api_save_logs_as(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        import datetime

        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        default_name = f"RoomStageLite-Log-{stamp}.log"
        cb = getattr(engine, "save_dialog_callback", None)
        if cb is None:
            return JSONResponse({"ok": False, "use_browser_download": True, "filename": default_name})

        chosen = await asyncio.to_thread(cb, default_name)
        if not chosen:
            return JSONResponse({"ok": False, "cancelled": True})

        dest = Path(chosen)
        if not dest.suffix:
            dest = dest.with_suffix(".log")
        snapshot = engine.build_dashboard_state()
        saved = await asyncio.to_thread(save_session_log_archive, dest, snapshot)
        logger.info("User saved session diagnostic log to %s", saved)
        return JSONResponse({"ok": True, "path": str(saved), "filename": saved.name})

    @app.get("/api/logs/download")
    async def api_download_logs(request: Request):
        if not allow_dashboard_remote and not _is_loopback_client(request):
            raise HTTPException(status_code=403, detail="Forbidden")
        import datetime

        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        filename = f"RoomStageLite-Log-{stamp}.log"
        content = build_session_log_text(engine.build_dashboard_state())
        return Response(
            content=content.encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.get("/api/client/device-telemetry")
    async def api_client_device_telemetry(token: str = "", client_id: str = "", lines: int = 300):
        if token != engine.config.join_token:
            raise HTTPException(status_code=403, detail="Invalid join token")
        if not client_id:
            raise HTTPException(status_code=400, detail="Missing client_id")
        entries = read_device_telemetry_logs(client_id, max_lines=max(20, min(1000, lines)))
        return JSONResponse({"ok": True, "client_id": client_id, "lines": entries})

    @app.post("/api/client/upload-log")
    async def api_client_upload_log(body: ClientLogUploadRequest):
        if body.token != engine.config.join_token:
            raise HTTPException(status_code=403, detail="Invalid join token")
        if not body.client_id or not body.content.strip():
            raise HTTPException(status_code=400, detail="Empty device log")
        dest = save_client_device_log(body.client_id, body.device_name, body.content)
        logger.info("Saved single-device log from %s (%s) -> %s", body.device_name or "phone", body.client_id, dest.name)
        return JSONResponse({"ok": True, "filename": dest.name, "path": str(dest)})

    @app.websocket("/ws/dashboard")
    async def ws_dashboard(websocket: WebSocket):
        if not allow_dashboard_remote and not _is_loopback_client(websocket):
            await websocket.close(code=1008)
            return
        await websocket.accept()
        engine.register_dashboard(websocket)
        try:
            await websocket.send_json({"type": "state", "data": engine.build_dashboard_state()})
            while True:
                _ = await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            engine.unregister_dashboard(websocket)

    @app.websocket("/ws/client")
    async def ws_client(websocket: WebSocket):
        await websocket.accept()
        phone = None
        try:
            hello = await asyncio.wait_for(websocket.receive_json(), timeout=8.0)
            if hello.get("type") != "hello" or hello.get("token") != engine.config.join_token:
                await websocket.close(code=1008, reason="Invalid join token")
                return

            client_ip = websocket.client.host if websocket.client else "unknown"
            phone = await engine.register_phone_client(
                websocket=websocket,
                name=str(hello.get("name") or "手机浏览器")[:48],
                ip=client_ip,
                client_id=str(hello.get("clientId") or "")[:40] or None,
                mic_capable=bool(hello.get("micCapable", False)),
                has_worklet=bool(hello.get("hasWorklet", False)),
                secure_context=bool(hello.get("secureContext", False)),
            )

            params = engine.coordinator.get_phone_sync_params(phone.client_id)
            media_state = dict(engine._media_state)
            spatial_cfg = engine.get_phone_spatial_payload(phone.client_id)
            await websocket.send_json(
                {
                    "type": "welcome",
                    "clientId": phone.client_id,
                    "sampleRate": SAMPLE_RATE,
                    "frameMs": FRAME_MS,
                    "codec": engine.config.codec,
                    "masterVolume": engine.config.master_volume,
                    "masterMuted": engine.config.master_muted,
                    "loudnessDb": round(float(engine.config.device_loudness_db.get(phone.client_id, 0.0)), 1),
                    "mediaState": media_state,
                    "spatial": spatial_cfg,
                    **params,
                }
            )

            while True:
                msg = await websocket.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                if msg.get("text") is not None:
                    import json

                    data = json.loads(msg["text"])
                    await engine.handle_phone_json(phone, data)
                elif msg.get("bytes") is not None:
                    engine.handle_phone_binary(phone, msg["bytes"])
        except (WebSocketDisconnect, asyncio.TimeoutError):
            pass
        except Exception as exc:
            logger.debug("Phone websocket closed: %s", exc)
        finally:
            if phone is not None:
                await engine.unregister_phone_client(phone.client_id)

    return app
