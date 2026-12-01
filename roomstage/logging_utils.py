"""Persistent rotating application & sync telemetry logging under %LOCALAPPDATA%/RoomStage Lite/logs."""

from __future__ import annotations

import datetime
import json
import logging
import re
import sys
import time
import zipfile
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Dict, List

from roomstage.config import get_app_data_dir

_INITIALIZED = False


def get_logs_dir() -> Path:
    path = get_app_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_app_log_path() -> Path:
    return get_logs_dir() / "roomstage.log"


def get_telemetry_log_path() -> Path:
    return get_logs_dir() / "roomstage-telemetry.jsonl"


def setup_logging(level: int = logging.INFO, overwrite: bool = False) -> None:
    global _INITIALIZED
    if _INITIALIZED:
        return
    _INITIALIZED = True

    app_path = get_app_log_path()
    tel_path = get_telemetry_log_path()
    if overwrite:
        # Note: Python's RotatingFileHandler forces mode='a' whenever maxBytes > 0,
        # so explicitly clear previous live session logs on fresh app launch.
        for p in (app_path, tel_path):
            try:
                p.write_text("", encoding="utf-8")
            except Exception:
                pass
            backup = p.with_name(f"{p.name}.1")
            if backup.exists():
                try:
                    backup.unlink()
                except Exception:
                    pass

    root = logging.getLogger()
    root.setLevel(level)
    fmt = logging.Formatter("[%(asctime)s] %(levelname)s %(name)s: %(message)s")

    # Console handler (skip when running as a windowless frozen exe where sys.stderr is None)
    if sys.stderr is not None and not any(
        isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler) for h in root.handlers
    ):
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)

    # Current-session app log (overwritten on normal app launch; rotates at 5 MB within one session)
    fh = RotatingFileHandler(
        app_path,
        maxBytes=5 * 1024 * 1024,
        backupCount=1,
        encoding="utf-8",
    )
    fh.setFormatter(fmt)
    root.addHandler(fh)

    # Current-session structured telemetry log (overwritten on normal app launch)
    tlog = logging.getLogger("roomstage.telemetry")
    tlog.setLevel(logging.INFO)
    tlog.propagate = False
    tfh = RotatingFileHandler(
        tel_path,
        maxBytes=5 * 1024 * 1024,
        backupCount=1,
        encoding="utf-8",
    )
    tfh.setFormatter(logging.Formatter("%(message)s"))
    tlog.addHandler(tfh)


def flush_logging() -> None:
    for logger_name in ("", "roomstage.telemetry"):
        lg = logging.getLogger(logger_name)
        for h in lg.handlers:
            try:
                h.flush()
            except Exception:
                pass


def build_session_log_text(snapshot: Dict[str, Any]) -> str:
    """Build a complete single-file text report combining current session logs, telemetry, and JSON snapshot."""
    flush_logging()
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    app_path = get_app_log_path()
    tel_path = get_telemetry_log_path()
    app_text = app_path.read_text(encoding="utf-8", errors="replace").strip() if app_path.exists() else "(暂无运行日志)"
    tel_text = tel_path.read_text(encoding="utf-8", errors="replace").strip() if tel_path.exists() else "(暂无同步遥测)"
    snap_text = json.dumps(snapshot, ensure_ascii=False, indent=2)
    return (
        "========================================================================\n"
        "ROOMSTAGE LITE SESSION DIAGNOSTIC LOG REPORT\n"
        "========================================================================\n"
        f"Exported At : {now_str}\n"
        f"App Log     : {app_path}\n"
        f"Telemetry   : {tel_path}\n\n"
        "--- [1] APPLICATION LOG (roomstage.log) ---\n"
        f"{app_text}\n\n"
        "--- [2] SYNC TELEMETRY (roomstage-telemetry.jsonl) ---\n"
        f"{tel_text}\n\n"
        "--- [3] CURRENT DIAGNOSTICS SNAPSHOT (JSON) ---\n"
        f"{snap_text}\n"
    )


def save_session_log_archive(dest_path: Path, snapshot: Dict[str, Any]) -> Path:
    """Save current session diagnostics & logs to user-chosen destination (.log/.txt, .zip, or .json)."""
    flush_logging()
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    suffix = dest.suffix.lower()

    if suffix == ".zip":
        app_path = get_app_log_path()
        tel_path = get_telemetry_log_path()
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            if app_path.exists():
                zf.write(app_path, arcname="roomstage.log")
            if tel_path.exists():
                zf.write(tel_path, arcname="roomstage-telemetry.jsonl")
            zf.writestr("diagnostics.json", json.dumps(snapshot, ensure_ascii=False, indent=2))
            # Also include any single-device logs uploaded by phones
            for p in sorted(get_logs_dir().glob("device-*.log")):
                zf.write(p, arcname=f"phones/{p.name}")
    elif suffix == ".json":
        app_path = get_app_log_path()
        tel_path = get_telemetry_log_path()
        payload = {
            "exported_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "diagnostics": snapshot,
            "app_log": app_path.read_text(encoding="utf-8", errors="replace").splitlines() if app_path.exists() else [],
            "telemetry_jsonl": tel_path.read_text(encoding="utf-8", errors="replace").splitlines() if tel_path.exists() else [],
        }
        dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        dest.write_text(build_session_log_text(snapshot), encoding="utf-8")
    return dest


def write_telemetry_record(record: Dict[str, Any]) -> None:
    setup_logging()
    payload = {"ts": round(time.time(), 3), **record}
    logging.getLogger("roomstage.telemetry").info(json.dumps(payload, ensure_ascii=False))


def read_recent_app_logs(max_lines: int = 150) -> str:
    path = get_app_log_path()
    if not path.exists():
        return "暂无运行日志。"
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:])
    except Exception as exc:
        return f"读取日志失败: {exc}"


def read_device_telemetry_logs(device_id: str, max_lines: int = 300) -> List[str]:
    """Return host-side structured telemetry lines filtered strictly for a single device_id."""
    if not device_id:
        return []
    path = get_telemetry_log_path()
    if not path.exists():
        return []
    matched: List[str] = []
    try:
        raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for raw in raw_lines[-2000:]:
            if not raw.strip():
                continue
            try:
                rec = json.loads(raw)
            except Exception:
                continue
            devs = rec.get("devices") or []
            target = next((d for d in devs if d.get("id") == device_id), None)
            if target is None:
                continue
            ts = rec.get("ts")
            ts_str = (
                datetime.datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                if isinstance(ts, (int, float))
                else "-"
            )
            matched.append(
                f"[{ts_str}] target={rec.get('common_target_ms', 0):.1f}ms "
                f"err={float(target.get('err_ms', 0)):+.2f}ms "
                f"rate={float(target.get('rate_ppm', 0)):+.1f}ppm "
                f"buf={float(target.get('headroom_ms', 0)):.0f}ms "
                f"rtt={float(target.get('rtt_ms', 0)):.1f}ms "
                f"jitter={float(target.get('jitter_ms', 0)):.1f}ms "
                f"drift={float(target.get('drift_ppm', 0)):+.1f}ppm "
                f"underruns={int(target.get('underruns', 0))} "
                f"resyncs={int(target.get('resyncs', 0))} "
                f"health={target.get('health', '-')}"
            )
    except Exception:
        return []
    return matched[-max_lines:]


def save_client_device_log(client_id: str, device_name: str, content: str) -> Path:
    """Persist an uploaded single-device log file safely inside the RoomStage Lite logs directory."""
    safe_id = re.sub(r"[^A-Za-z0-9_-]+", "_", (client_id or "device").strip())[:32].strip("_") or "device"
    safe_name = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff_-]+", "_", (device_name or "").strip())[:28].strip("_")
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    prefix = f"device-{safe_name}-{safe_id}" if safe_name else f"device-{safe_id}"
    filename = f"{prefix}-{stamp}.log"
    dest = (get_logs_dir() / filename).resolve()
    logs_root = get_logs_dir().resolve()
    if logs_root not in dest.parents:
        raise ValueError("Invalid log path")
    # Cap uploaded log size to 2 MB
    capped = content[: 2 * 1024 * 1024]
    dest.write_text(capped, encoding="utf-8", errors="replace")
    return dest
