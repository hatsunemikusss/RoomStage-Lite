"""Windows WASAPI audio device enumeration via PyAudioWPatch."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional

from roomstage.audio.pa_host import pa_host

try:
    import pyaudiowpatch as pyaudio
except ImportError:  # pragma: no cover - fallback for non-Windows test environments
    pyaudio = None


@dataclass
class AudioEndpointInfo:
    id: str
    index: int
    name: str
    kind: str  # "render" | "loopback" | "mic"
    channels: int
    default_sample_rate: int
    is_default: bool = False
    is_virtual_cable: bool = False
    default_low_latency_ms: float = 0.0

    def to_dict(self) -> Dict:
        return asdict(self)


def _stable_id(kind: str, name: str) -> str:
    digest = hashlib.sha1(f"{kind}:{name}".encode("utf-8")).hexdigest()[:12]
    return f"{kind}_{digest}"


def _is_vbcable_name(name: str) -> bool:
    low = name.lower()
    return "vb-audio virtual cable" in low or "cable input" in low or "cable output" in low


def enumerate_audio_devices() -> Dict[str, List[AudioEndpointInfo]]:
    """Return categorized Windows WASAPI render, loopback/capture, and microphone endpoints."""
    result: Dict[str, List[AudioEndpointInfo]] = {
        "render": [],
        "capture": [],
        "microphones": [],
    }
    if pyaudio is None:
        return result

    pa_host.refresh_if_idle()

    def _scan(pa) -> None:
        try:
            wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        except OSError:
            return

        wasapi_idx = int(wasapi_info["index"])
        default_out_idx = int(wasapi_info.get("defaultOutputDevice", -1))
        default_in_idx = int(wasapi_info.get("defaultInputDevice", -1))

        count = pa.get_device_count()
        for idx in range(count):
            info = pa.get_device_info_by_index(idx)
            if int(info.get("hostApi", -1)) != wasapi_idx:
                continue

            name = str(info.get("name", f"Device {idx}")).strip()
            max_in = int(info.get("maxInputChannels", 0))
            max_out = int(info.get("maxOutputChannels", 0))
            sr = int(round(float(info.get("defaultSampleRate", 48000))))
            is_loopback = bool(info.get("isLoopbackDevice", False))
            is_vbc = _is_vbcable_name(name)

            if max_out > 0 and not is_loopback:
                low_lat = float(info.get("defaultLowOutputLatency", 0.01)) * 1000.0
                result["render"].append(
                    AudioEndpointInfo(
                        id=_stable_id("render", name),
                        index=idx,
                        name=name,
                        kind="render",
                        channels=min(2, max_out),
                        default_sample_rate=sr,
                        is_default=(idx == default_out_idx),
                        is_virtual_cable=is_vbc,
                        default_low_latency_ms=round(low_lat, 2),
                    )
                )

            if max_in > 0:
                low_lat = float(info.get("defaultLowInputLatency", 0.01)) * 1000.0
                if is_loopback:
                    result["capture"].append(
                        AudioEndpointInfo(
                            id=_stable_id("loopback", name),
                            index=idx,
                            name=name,
                            kind="loopback",
                            channels=min(2, max_in),
                            default_sample_rate=sr,
                            is_default=(is_vbc and "cable input" in name.lower()),
                            is_virtual_cable=is_vbc,
                            default_low_latency_ms=round(low_lat, 2),
                        )
                    )
                else:
                    # CABLE Output is a direct virtual capture source (great alternative to loopback)
                    if is_vbc and "cable output" in name.lower():
                        result["capture"].append(
                            AudioEndpointInfo(
                                id=_stable_id("capture", name),
                                index=idx,
                                name=name,
                                kind="capture",
                                channels=min(2, max_in),
                                default_sample_rate=sr,
                                is_default=True,
                                is_virtual_cable=True,
                                default_low_latency_ms=round(low_lat, 2),
                            )
                        )
                    else:
                        result["microphones"].append(
                            AudioEndpointInfo(
                                id=_stable_id("mic", name),
                                index=idx,
                                name=name,
                                kind="mic",
                                channels=max_in,
                                default_sample_rate=sr,
                                is_default=(idx == default_in_idx),
                                is_virtual_cable=is_vbc,
                                default_low_latency_ms=round(low_lat, 2),
                            )
                        )

        # Sort capture sources so CABLE Input [Loopback] (most reliable on Windows WASAPI,
        # unaffected by Microphone Privacy settings) appears first.
        result["capture"].sort(
            key=lambda d: (
                0 if (d.is_virtual_cable and "cable input" in d.name.lower() and "16ch" not in d.name.lower()) else
                1 if (d.is_virtual_cable and "cable output" in d.name.lower()) else
                2 if (not d.is_virtual_cable) else
                3,
                d.name,
            )
        )
        # Sort render devices: physical defaults first, virtual cable last
        result["render"].sort(
            key=lambda d: (1 if d.is_virtual_cable else 0, 0 if d.is_default else 1, d.name)
        )
        result["microphones"].sort(key=lambda d: (0 if d.is_default else 1, d.name))

    pa_host.run_locked(_scan)
    return result


def find_device_by_id_or_name(
    devices: List[AudioEndpointInfo],
    identifier: Optional[str],
) -> Optional[AudioEndpointInfo]:
    if not identifier:
        return None
    for d in devices:
        if d.id == identifier or d.name == identifier:
            return d
    low = identifier.lower()
    for d in devices:
        if low in d.name.lower():
            return d
    return None
