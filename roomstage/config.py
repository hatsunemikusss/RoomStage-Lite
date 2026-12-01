"""Persistent configuration and calibration cache for RoomStage Lite."""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional


APP_NAME = "RoomStageLite"
APP_DISPLAY_NAME = "RoomStage Lite · 全屋声场青春版"
SAMPLE_RATE = 48000
CHANNELS = 2
FRAME_MS = 20
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000  # 960 stereo frames


def get_app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    # One-time seamless migration from legacy local folder name so existing calibration caches survive upgrade
    cfg_file = path / "config.json"
    if not cfg_file.exists():
        legacy_cfg = Path(base) / "SyncWave" / "config.json"
        if legacy_cfg.exists():
            try:
                cfg_file.write_text(legacy_cfg.read_text(encoding="utf-8"), encoding="utf-8")
            except Exception:
                pass
    return path


@dataclass
class DeviceCalibrationRecord:
    device_id: str
    device_name: str
    device_type: str  # "local" | "phone"
    measured_acoustic_ms: float
    anchor_offset_ms: float = 0.0
    manual_trim_ms: float = 0.0
    snr_db: float = 0.0
    spread_ms: float = 0.0
    confidence: float = 0.0
    calibrated_at_epoch: float = 0.0


@dataclass
class LocalOutputConfig:
    device_index: int
    device_name: str
    enabled: bool = True
    volume: float = 1.0
    muted: bool = False
    manual_trim_ms: float = 0.0


@dataclass
class RoomStageConfig:
    https_port: int = 8443
    http_port: int = 8080
    sample_rate: int = SAMPLE_RATE
    frame_ms: int = FRAME_MS
    safety_margin_ms: float = 60.0
    min_target_ms: float = 120.0
    max_target_ms: float = 2000.0
    codec: str = "pcm16"  # "pcm16" | "adpcm"
    auto_route_vbcable: bool = True
    preferred_capture_device: Optional[str] = None
    preferred_mic_device: Optional[str] = None
    selected_lan_ip: Optional[str] = None
    mdns_hostname: str = "roomstage"
    join_token: str = field(default_factory=lambda: secrets.token_hex(32))
    selected_local_outputs: List[str] = field(default_factory=list)
    local_volumes: Dict[str, float] = field(default_factory=dict)
    local_muted: Dict[str, bool] = field(default_factory=dict)
    phone_volumes: Dict[str, float] = field(default_factory=dict)
    phone_muted: Dict[str, bool] = field(default_factory=dict)
    master_volume: float = 1.0
    master_muted: bool = False
    playback_mode: str = "whole_home"  # "whole_home" | "multi_stereo"
    spatial_preset: str = "auto"
    device_roles: Dict[str, str] = field(default_factory=dict)
    device_loudness_db: Dict[str, float] = field(default_factory=dict)
    crossover_hz: float = 120.0
    satellite_hpf: bool = True
    device_aliases: Dict[str, str] = field(default_factory=dict)
    local_trims_ms: Dict[str, float] = field(default_factory=dict)
    last_mic_baseline_ms: float = 12.0
    calibration_cache: Dict[str, Dict] = field(default_factory=dict)

    @property
    def config_path(self) -> Path:
        return get_app_data_dir() / "config.json"

    def save(self, path: Optional[Path] = None) -> None:
        target = path or self.config_path
        target.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "RoomStageConfig":
        target = path or (get_app_data_dir() / "config.json")
        if not target.exists():
            cfg = cls()
            cfg.save(target)
            return cfg
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
            valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
            filtered = {k: v for k, v in raw.items() if k in valid_fields}
            cfg = cls(**filtered)
            if not cfg.join_token or len(cfg.join_token) < 32:
                cfg.join_token = secrets.token_hex(32)
                cfg.save(target)
            return cfg
        except Exception:
            cfg = cls()
            cfg.save(target)
            return cfg
