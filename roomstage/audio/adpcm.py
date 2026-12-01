"""Stateless per-frame Stereo IMA-ADPCM 4:1 codec (0ms lookahead latency).

Every encoded frame carries its own 8-byte predictor/index header so packet loss
or resync jumps never propagate state errors across frames. Matches the JS decoder
in roomstage/web/client/audio-worklet.js bit-for-bit.
"""

from __future__ import annotations

import struct
from typing import Tuple

import numpy as np

INDEX_TABLE = (
    -1, -1, -1, -1, 2, 4, 6, 8,
    -1, -1, -1, -1, 2, 4, 6, 8,
)

STEP_TABLE = (
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17,
    19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
    130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
    337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
    876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
    2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
    5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
    15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767,
)


def _encode_channel(samples: np.ndarray, init_index: int = 0) -> Tuple[int, int, bytearray]:
    """Encode 1D int16 samples. First sample is stored in header; remaining packed as 4-bit nibbles."""
    n = len(samples)
    if n == 0:
        return 0, 0, bytearray()
    predictor = int(samples[0])
    index = max(0, min(88, init_index))
    out = bytearray((n - 1 + 1) // 2)
    step_table = STEP_TABLE
    index_table = INDEX_TABLE

    for i in range(1, n):
        sample = int(samples[i])
        diff = sample - predictor
        sign = 0
        if diff < 0:
            sign = 8
            diff = -diff

        step = step_table[index]
        nibble = 0
        vpdiff = step >> 3
        if diff >= step:
            nibble |= 4
            diff -= step
            vpdiff += step
        step >>= 1
        if diff >= step:
            nibble |= 2
            diff -= step
            vpdiff += step
        step >>= 1
        if diff >= step:
            nibble |= 1
            vpdiff += step

        if sign:
            predictor -= vpdiff
        else:
            predictor += vpdiff

        if predictor > 32767:
            predictor = 32767
        elif predictor < -32768:
            predictor = -32768

        nibble |= sign
        index += index_table[nibble]
        if index < 0:
            index = 0
        elif index > 88:
            index = 88

        j = i - 1
        if (j & 1) == 0:
            out[j >> 1] = nibble & 0x0F
        else:
            out[j >> 1] |= (nibble & 0x0F) << 4

    return int(samples[0]), max(0, min(88, init_index)), out


def encode_stereo_adpcm(pcm_int16: np.ndarray) -> bytes:
    """Encode stereo int16 array of shape (N, 2) into stateless IMA-ADPCM bytes.

    Layout:
      Header (8 bytes): <hBhBH  -> left_pred, left_idx, right_pred, right_idx, frame_count
      Body: left_nibbles followed by right_nibbles.
    """
    arr = np.asarray(pcm_int16, dtype=np.int16)
    if arr.ndim == 1:
        arr = arr.reshape(-1, 2)
    n = arr.shape[0]
    if n == 0:
        return struct.pack("<hBhBH", 0, 0, 0, 0, 0)

    # Estimate sensible initial step index from first delta to avoid transient ramp
    l_idx = _guess_init_index(arr[:, 0])
    r_idx = _guess_init_index(arr[:, 1])
    l_pred, l_idx, l_bytes = _encode_channel(arr[:, 0], l_idx)
    r_pred, r_idx, r_bytes = _encode_channel(arr[:, 1], r_idx)

    header = struct.pack("<hBhBH", l_pred, l_idx, r_pred, r_idx, n)
    return header + bytes(l_bytes) + bytes(r_bytes)


def _guess_init_index(ch: np.ndarray) -> int:
    if len(ch) < 2:
        return 0
    d = abs(int(ch[1]) - int(ch[0]))
    for idx, step in enumerate(STEP_TABLE):
        if step >= d:
            return idx
    return 88


def _decode_channel(pred: int, index: int, nibbles: bytes, n: int) -> np.ndarray:
    out = np.empty(n, dtype=np.int16)
    if n == 0:
        return out
    predictor = int(pred)
    out[0] = predictor
    step_table = STEP_TABLE
    index_table = INDEX_TABLE

    for i in range(1, n):
        j = i - 1
        byte = nibbles[j >> 1]
        nibble = (byte & 0x0F) if (j & 1) == 0 else ((byte >> 4) & 0x0F)
        step = step_table[index]
        vpdiff = step >> 3
        if nibble & 4:
            vpdiff += step
        if nibble & 2:
            vpdiff += step >> 1
        if nibble & 1:
            vpdiff += step >> 2
        if nibble & 8:
            predictor -= vpdiff
        else:
            predictor += vpdiff
        if predictor > 32767:
            predictor = 32767
        elif predictor < -32768:
            predictor = -32768
        out[i] = predictor
        index += index_table[nibble]
        if index < 0:
            index = 0
        elif index > 88:
            index = 88
    return out


def decode_stereo_adpcm(data: bytes) -> np.ndarray:
    """Decode stateless stereo IMA-ADPCM bytes back to shape (N, 2) int16 array."""
    l_pred, l_idx, r_pred, r_idx, n = struct.unpack_from("<hBhBH", data, 0)
    if n == 0:
        return np.zeros((0, 2), dtype=np.int16)
    chan_bytes = (n - 1 + 1) // 2
    left_nib = data[8 : 8 + chan_bytes]
    right_nib = data[8 + chan_bytes : 8 + 2 * chan_bytes]
    left = _decode_channel(l_pred, l_idx, left_nib, n)
    right = _decode_channel(r_pred, r_idx, right_nib, n)
    return np.column_stack((left, right))
