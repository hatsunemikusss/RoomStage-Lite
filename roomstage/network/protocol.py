"""Binary audio frame packing/unpacking shared between Windows host and browser clients."""

from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np

from roomstage.audio.adpcm import decode_stereo_adpcm, encode_stereo_adpcm

MAGIC = 0x5357  # "SW"
HEADER_FMT = "<HBBIdQHH"
HEADER_SIZE = struct.calcsize(HEADER_FMT)  # 28 bytes

FRAME_TYPE_PLAYBACK = 1
FRAME_TYPE_CALIBRATION = 2

CODEC_PCM16 = 0
CODEC_ADPCM = 1


@dataclass
class AudioPacketHeader:
    frame_type: int
    codec: int
    seq: int
    capture_pts_ms: float
    sample_index: int
    frame_count: int
    burst_id: int


def pack_audio_frame(
    stereo_float32: np.ndarray,
    seq: int,
    capture_pts_ms: float,
    sample_index: int,
    frame_type: int = FRAME_TYPE_PLAYBACK,
    codec: int = CODEC_PCM16,
    burst_id: int = 0,
) -> bytes:
    """Serialize a 48kHz stereo Float32 frame into a compact 28-byte-headed binary packet."""
    arr = np.asarray(stereo_float32, dtype=np.float32)
    if arr.ndim == 1:
        arr = np.column_stack((arr, arr))
    frame_count = int(arr.shape[0])
    pcm16 = np.clip(np.round(arr * 32767.0), -32768, 32767).astype("<i2")

    if codec == CODEC_ADPCM:
        payload = encode_stereo_adpcm(pcm16)
    else:
        codec = CODEC_PCM16
        payload = np.ascontiguousarray(pcm16).tobytes()

    header = struct.pack(
        HEADER_FMT,
        MAGIC,
        frame_type,
        codec,
        seq & 0xFFFFFFFF,
        float(capture_pts_ms),
        sample_index & 0xFFFFFFFFFFFFFFFF,
        frame_count,
        burst_id & 0xFFFF,
    )
    return header + payload


def unpack_audio_frame(data: bytes) -> tuple[AudioPacketHeader, np.ndarray]:
    """Deserialize binary audio packet back into (header, float32_stereo[N, 2])."""
    if len(data) < HEADER_SIZE:
        raise ValueError("Packet shorter than header")
    magic, ftype, codec, seq, pts_ms, sidx, fcount, burst_id = struct.unpack_from(HEADER_FMT, data, 0)
    if magic != MAGIC:
        raise ValueError(f"Invalid magic: 0x{magic:04x}")
    payload = data[HEADER_SIZE:]
    if codec == CODEC_ADPCM:
        pcm16 = decode_stereo_adpcm(payload)
    else:
        pcm16 = np.frombuffer(payload, dtype="<i2").reshape(-1, 2)
    hdr = AudioPacketHeader(
        frame_type=ftype,
        codec=codec,
        seq=seq,
        capture_pts_ms=pts_ms,
        sample_index=sidx,
        frame_count=fcount,
        burst_id=burst_id,
    )
    return hdr, (pcm16.astype(np.float32) / 32768.0)
