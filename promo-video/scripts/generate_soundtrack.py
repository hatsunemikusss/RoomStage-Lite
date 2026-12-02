"""Generate an upbeat 74.00s 128 BPM Swiss-modern electronic soundtrack & snappy UI/acoustic SFX
for RoomStage Lite (全屋声场青春版) Promo Video v2.

Features real RoomStage Lite ESS chirp + LR24 120Hz crossover showcase, snappy whip-whooshes,
tactile UI clicks, audible 135ms echo -> zero-echo snap, and stereo L/R panning moments.
"""

from __future__ import annotations

import math
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from roomstage.acoustic.dsp import generate_log_chirp
from roomstage.audio.spatial_dsp import SpatialChannelProcessor

SR = 48000
DURATION_S = 74.0
TOTAL_SAMPLES = int(round(DURATION_S * SR))
BPM = 128.0
BEAT_S = 60.0 / BPM  # 0.46875 s


def _add(buf: np.ndarray, start_s: float, clip: np.ndarray, gain: float = 1.0) -> None:
    i0 = int(round(start_s * SR))
    if i0 >= buf.shape[0]:
        return
    if i0 < 0:
        clip = clip[-i0:]
        i0 = 0
    n = min(clip.shape[0], buf.shape[0] - i0)
    if n <= 0:
        return
    if clip.ndim == 1:
        buf[i0 : i0 + n, 0] += clip[:n] * gain
        buf[i0 : i0 + n, 1] += clip[:n] * gain
    else:
        buf[i0 : i0 + n] += clip[:n] * gain


def _pan_stereo(mono: np.ndarray, pan: float) -> np.ndarray:
    ang = (np.clip(pan, -1.0, 1.0) + 1.0) * 0.25 * math.pi
    return np.column_stack((mono * math.cos(ang), mono * math.sin(ang))).astype(np.float32)


def _kick(dur_s: float = 0.24, f_start: float = 155.0, f_end: float = 48.0) -> np.ndarray:
    n = int(round(dur_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    freq = f_end + (f_start - f_end) * np.exp(-32.0 * t)
    phase = 2.0 * np.pi * np.cumsum(freq) / SR
    env = np.exp(-13.5 * t) * (1.0 - np.exp(-1100.0 * t))
    click = 0.26 * np.sin(2.0 * np.pi * 2000.0 * t) * np.exp(-320.0 * t)
    return np.tanh((np.sin(phase) * 1.2 + click) * env).astype(np.float32)


def _clap(rng: np.random.Generator) -> np.ndarray:
    n = int(round(0.11 * SR))
    t = np.arange(n, dtype=np.float64) / SR
    noise = rng.standard_normal(n)
    filt = sosfilt(butter(3, [900.0, 4800.0], btype="bandpass", fs=SR, output="sos"), noise)
    env = (
        np.exp(-65.0 * t)
        + 0.7 * np.exp(-65.0 * np.maximum(0.0, t - 0.011)) * (t >= 0.011)
        + 0.45 * np.exp(-36.0 * np.maximum(0.0, t - 0.022)) * (t >= 0.022)
    )
    return (filt * env * 0.22).astype(np.float32)


def _hihat(rng: np.random.Generator, dur_s: float = 0.038, bright: bool = False) -> np.ndarray:
    n = int(round(dur_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    noise = rng.standard_normal(n)
    filt = sosfilt(butter(4, 7800.0 if bright else 6000.0, btype="highpass", fs=SR, output="sos"), noise)
    env = np.exp(-(85.0 if bright else 135.0) * t) * (1.0 - np.exp(-1600.0 * t))
    return (filt * env * 0.25).astype(np.float32)


def _whoosh(rng: np.random.Generator, dur_s: float = 0.26) -> np.ndarray:
    n = int(round(dur_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    u = t / dur_s
    noise = rng.standard_normal(n)
    filt = sosfilt(butter(3, [350.0, 3600.0], btype="bandpass", fs=SR, output="sos"), noise)
    env = np.sin(math.pi * u) ** 1.7
    return (filt * env * 0.24).astype(np.float32)


def _swiss_click(freq_hz: float = 1280.0, dur_s: float = 0.016) -> np.ndarray:
    n = int(round(dur_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    sig = (
        0.72 * np.sin(2.0 * np.pi * freq_hz * t)
        + 0.28 * np.sin(2.0 * np.pi * freq_hz * 2.3 * t)
    ) * np.exp(-250.0 * t) * (1.0 - np.exp(-2800.0 * t))
    return sig.astype(np.float32)


def _ui_pop(freq_hz: float = 1650.0) -> np.ndarray:
    n = int(round(0.032 * SR))
    t = np.arange(n, dtype=np.float64) / SR
    freq = freq_hz * (0.82 + 0.32 * np.exp(-110.0 * t))
    phase = 2.0 * np.pi * np.cumsum(freq) / SR
    env = np.exp(-130.0 * t) * (1.0 - np.exp(-2200.0 * t))
    return (np.sin(phase) * env * 0.42).astype(np.float32)


def _synth_pluck(freq_hz: float, dur_s: float) -> np.ndarray:
    n = int(round(dur_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    attack = 1.0 - np.exp(-160.0 * t)
    sig = (
        0.64 * np.sin(2.0 * np.pi * freq_hz * t) * np.exp(-3.2 * t)
        + 0.24 * np.sin(2.0 * np.pi * freq_hz * 2.0 * t) * np.exp(-6.5 * t)
        + 0.12 * np.sin(2.0 * np.pi * freq_hz * 3.0 * t) * np.exp(-12.0 * t)
    ) * attack
    fade = min(int(0.04 * SR), n // 4)
    if fade > 0:
        sig[-fade:] *= np.linspace(1.0, 0.0, fade)
    return sig.astype(np.float32)


def _warm_pad_chord(midis: list[int], dur_s: float) -> np.ndarray:
    n = int(round(dur_s * SR))
    out = np.zeros((n, 2), dtype=np.float32)
    t = np.arange(n, dtype=np.float64) / SR
    env = (1.0 - np.exp(-8.0 * t)) * np.exp(-0.65 * t)
    fade = min(int(0.15 * SR), n // 4)
    if fade > 0:
        env[-fade:] *= np.linspace(1.0, 0.0, fade)
    for k, m in enumerate(midis):
        hz = midi_to_hz(m)
        tone = (0.72 * np.sin(2.0 * np.pi * hz * t) + 0.22 * np.sin(2.0 * np.pi * hz * 2.0 * t) * np.exp(-2.2 * t)) * env
        pan = -0.42 + (k / max(1, len(midis) - 1)) * 0.84
        out += _pan_stereo(tone.astype(np.float32), pan) * 0.12
    return out


def _bass_pulse(freq_hz: float, dur_s: float) -> np.ndarray:
    n = int(round(dur_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    env = (1.0 - np.exp(-140.0 * t)) * np.exp(-4.6 * t)
    sig = (0.76 * np.sin(2.0 * np.pi * freq_hz * t) + 0.24 * np.sin(2.0 * np.pi * freq_hz * 2.0 * t) * np.exp(-7.0 * t)) * env
    return sig.astype(np.float32)


def _band_pink_noise(rng: np.random.Generator, dur_s: float) -> np.ndarray:
    n = int(round(dur_s * SR))
    white = rng.standard_normal(n)
    spec = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, d=1.0 / SR)
    scale = np.zeros_like(freqs)
    mask = (freqs >= 220.0) & (freqs <= 2000.0)
    scale[mask] = 1.0 / np.sqrt(np.maximum(freqs[mask], 1.0))
    pink = np.fft.irfft(spec * scale, n=n)
    rms = float(np.sqrt(np.mean(pink * pink) + 1e-12))
    pink = pink / rms * 0.13
    fade = int(0.03 * SR)
    pink[:fade] *= np.linspace(0.0, 1.0, fade)
    pink[-fade:] *= np.linspace(1.0, 0.0, fade)
    return pink.astype(np.float32)


def midi_to_hz(m: float) -> float:
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))


def build_soundtrack() -> np.ndarray:
    rng = np.random.default_rng(20261202)
    bgm = np.zeros((TOTAL_SAMPLES, 2), dtype=np.float32)
    sfx = np.zeros((TOTAL_SAMPLES, 2), dtype=np.float32)

    # Energetic uplifting Apple-keynote progression: Fmaj9 -> G6 -> Am9 -> Cmaj9
    chords = [
        (41, [57, 60, 64, 67, 72]),  # Fmaj9
        (43, [59, 62, 64, 69, 74]),  # G6/9
        (33, [55, 60, 64, 67, 71]),  # Am9
        (36, [60, 64, 67, 71, 74]),  # Cmaj9
    ]

    # ---------- SCENE 01 (0:00 - 0:07): Fast Hook — Audible Echo Clash -> Snap! ----------
    t_d = np.arange(int(6.4 * SR), dtype=np.float64) / SR
    drone = (0.09 * np.sin(2.0 * np.pi * midi_to_hz(36) * t_d) + 0.04 * np.sin(2.0 * np.pi * midi_to_hz(43) * t_d))
    drone *= np.minimum(1.0, t_d / 0.5) * np.clip((6.3 - t_d) / 0.5, 0.0, 1.0)
    _add(bgm, 0.0, drone.astype(np.float32), gain=0.9)

    echo_hit = _swiss_click(1050.0, 0.020)
    for bt in (0.9, 1.8, 2.7, 3.6, 4.5, 5.4):
        _add(sfx, bt, _pan_stereo(echo_hit, -0.78), gain=0.45)
        _add(sfx, bt + 0.135, _pan_stereo(echo_hit, +0.78), gain=0.40)
        if bt >= 2.7:
            _add(sfx, bt + 0.205, _pan_stereo(echo_hit, +0.15), gain=0.24)

    # Quick riser into Scene 02 at 7.0s
    _add(sfx, 6.45, _whoosh(rng, 0.52), gain=1.15)

    # ---------- SCENES 02 - 06 (7.0s - 65.0s): Upbeat 128 BPM Modern Kinetic Groove ----------
    kick_s = _kick()
    clap_s = _clap(rng)
    hat_s = _hihat(rng, bright=False)
    hat_b = _hihat(rng, bright=True)

    num_beats = int(round((65.0 - 7.0) / BEAT_S))  # ~124 beats
    for b in range(num_beats):
        t_b = 7.0 + b * BEAT_S
        bar = b // 4
        bi = b % 4
        chord_idx = (bar // 2) % len(chords)
        bass_m, notes = chords[chord_idx]

        # Duck slightly during Scene 04 acoustic chirp window (28.0s - 34.8s)
        in_chirp = 28.0 <= t_b < 34.8
        g_scale = 0.38 if in_chirp else 1.0

        # Energetic 4-on-the-floor kick + crisp clap on 1 & 3
        _add(bgm, t_b, kick_s, gain=(0.44 if bi in (0, 2) else 0.34) * g_scale)
        if bi in (1, 3) and not in_chirp:
            _add(bgm, t_b, clap_s, gain=0.38 * g_scale)

        # Crisp 16th/8th Swiss pulse hats
        _add(bgm, t_b + BEAT_S * 0.5, _pan_stereo(hat_b, -0.22 if (b % 2 == 0) else 0.22), gain=0.45 * g_scale)
        _add(bgm, t_b + BEAT_S * 0.25, _pan_stereo(hat_s, 0.14), gain=0.22 * g_scale)
        _add(bgm, t_b + BEAT_S * 0.75, _pan_stereo(hat_s, -0.14), gain=0.22 * g_scale)

        # Driving syncopated bassline
        if bi in (0, 2):
            _add(bgm, t_b, _bass_pulse(midi_to_hz(bass_m), 0.38), gain=0.34 * g_scale)
        if bi == 1 and not in_chirp:
            _add(bgm, t_b + BEAT_S * 0.5, _bass_pulse(midi_to_hz(bass_m + 12), 0.22), gain=0.18 * g_scale)
        if bi == 3 and not in_chirp:
            _add(bgm, t_b + BEAT_S * 0.5, _bass_pulse(midi_to_hz(bass_m + 7), 0.22), gain=0.20 * g_scale)

        # Bright synth chord stabs on bar start
        if b % 8 == 0:
            _add(bgm, t_b, _warm_pad_chord(notes, BEAT_S * 7.8), gain=(0.65 if in_chirp else 0.95))

        # Lively melodic pluck arpeggio throughout
        if not in_chirp:
            arp_m = notes[(b * 2 + bar) % len(notes)] + 12
            _add(bgm, t_b, _pan_stereo(_synth_pluck(midi_to_hz(arp_m), 0.26), -0.45 if (b % 2 == 0) else 0.45), gain=0.075)
            if bi in (0, 2):
                arp_m2 = notes[(b + 2) % len(notes)] + 12
                _add(bgm, t_b + BEAT_S * 0.5, _pan_stereo(_synth_pluck(midi_to_hz(arp_m2), 0.22), 0.35 if (b % 2 == 0) else -0.35), gain=0.06)

    # ---------- SCENE TRANSITION WHOOSHES & INTERACTIVE UI CLICKS ----------
    for wt in (12.85, 25.85, 36.85, 52.85, 64.85):
        _add(sfx, wt, _whoosh(rng, 0.26), gain=0.75)

    # Scene 02 (7.0s): Zero-echo brand snap!
    _add(sfx, 7.0, _swiss_click(1450.0, 0.022), gain=0.55)
    _add(sfx, 7.0, _kick(0.32, 165.0, 46.0), gain=0.52)

    # Scene 03 (13s - 26s): Interactive cursor clicks (check PC speaker, check BT, QR scan chime, phones connect!)
    _add(sfx, 15.2, _ui_pop(1500.0), gain=0.45)  # Check Realtek
    _add(sfx, 16.5, _ui_pop(1800.0), gain=0.45)  # Check Bluetooth
    _add(sfx, 20.4, _synth_pluck(midi_to_hz(79), 0.35), gain=0.22)  # QR scan ping 1
    _add(sfx, 20.55, _synth_pluck(midi_to_hz(84), 0.42), gain=0.22)  # QR scan ping 2
    _add(sfx, 22.8, _ui_pop(2100.0), gain=0.42)  # Phone 1 joined
    _add(sfx, 24.0, _ui_pop(2400.0), gain=0.42)  # Phone 2 joined

    # Scene 04 (26s - 37s): One-click align -> real ESS sweeps -> 3 crisp synchronized woodblock clicks!
    _add(sfx, 27.2, _ui_pop(1900.0), gain=0.48)  # Click "一键声学对齐"
    chirp = generate_log_chirp(sample_rate=SR, duration_s=0.22, f0=600.0, f1=6000.0, amplitude=0.20)
    _add(sfx, 28.8, _pan_stereo(chirp, -0.50), gain=0.68)  # PC chirp
    _add(sfx, 30.3, _pan_stereo(chirp, +0.50), gain=0.68)  # Phone chirp
    _add(sfx, 31.8, _synth_pluck(midi_to_hz(84), 0.45), gain=0.22)  # Lock chime!
    v_click = _swiss_click(1240.0, 0.015)
    for vt in (33.0, 33.47, 33.94):
        _add(sfx, vt, v_click, gain=0.55)

    # Scene 05 (37s - 53s): Whole-Home -> 2.0 L/R pan -> 2.1 LR24 SUB crossover -> Pink noise balance!
    _add(sfx, 40.2, _ui_pop(1850.0), gain=0.45)  # Switch to SPATIAL
    # 2.0 L/R stereo sparkle showcase (41.0s - 44.5s)
    for nt, m_n, p in ((41.2, 74, -0.90), (42.1, 79, +0.90), (43.0, 81, -0.90), (43.9, 86, +0.90)):
        _add(sfx, nt, _pan_stereo(_synth_pluck(midi_to_hz(m_n), 0.50), p), gain=0.26)

    # 2.1 Real LR24 120Hz SUB showcase (44.8s - 48.6s)
    i0, i1 = int(round(44.8 * SR)), int(round(48.6 * SR))
    seg = bgm[i0:i1].copy()
    sub_p = SpatialChannelProcessor(sample_rate=SR)
    sub_p.configure(mode="multi_stereo", role="SUB", has_sub=True, crossover_hz=120.0, satellite_hpf=True, sample_rate=SR)
    l_p = SpatialChannelProcessor(sample_rate=SR)
    l_p.configure(mode="multi_stereo", role="L", has_sub=True, crossover_hz=120.0, satellite_hpf=True, sample_rate=SR)
    r_p = SpatialChannelProcessor(sample_rate=SR)
    r_p.configure(mode="multi_stereo", role="R", has_sub=True, crossover_hz=120.0, satellite_hpf=True, sample_rate=SR)
    sub_only = sub_p.process(seg.copy())
    sat_st = np.column_stack((l_p.process(seg.copy())[:, 0], r_p.process(seg.copy())[:, 1]))
    t_seg = np.linspace(0.0, 3.8, seg.shape[0], dtype=np.float32)
    sat_mix = np.where(t_seg < 1.6, 0.16, np.clip((t_seg - 1.6) / 1.3, 0.16, 1.0))[:, None]
    sub_gain = np.where(t_seg < 2.0, 1.38, np.clip(1.38 - (t_seg - 2.0) * 0.25, 1.0, 1.38))[:, None]
    bgm[i0:i1] = sub_only * sub_gain + sat_st * sat_mix

    # Pink noise L <-> R balance check (49.4s L, 50.6s R)
    _add(sfx, 49.4, _pan_stereo(_band_pink_noise(rng, 0.85), -0.82), gain=0.42)
    _add(sfx, 50.6, _pan_stereo(_band_pink_noise(rng, 0.85), +0.82), gain=0.42)

    # Scene 06 (53s - 65s): Mobile remote track skip + volume slide + screen lock click
    _add(sfx, 56.2, _ui_pop(2050.0), gain=0.44)  # Tap "下一首"
    _add(sfx, 59.0, _ui_pop(1700.0), gain=0.35)  # Drag volume
    _add(sfx, 61.6, _swiss_click(1600.0, 0.014), gain=0.42)  # Phone screen lock click (music keeps playing!)

    # Scene 07 (65s - 74s): Energetic montage hits -> Lush warm resolving outro
    for ht in (65.4, 66.2, 67.0, 67.8):
        _add(sfx, ht, _ui_pop(1500.0 + (ht - 65.4) * 350.0), gain=0.38)
    _add(bgm, 68.4, _warm_pad_chord([48, 60, 64, 67, 71, 74, 79], 5.4), gain=1.15)
    _add(bgm, 68.4, _bass_pulse(midi_to_hz(36), 2.8), gain=0.38)
    _add(sfx, 68.4, _kick(0.32, 150.0, 44.0), gain=0.46)
    _add(sfx, 71.5, _swiss_click(1360.0, 0.018), gain=0.25)

    # Master mix with gentle soft limiter & clean fades
    mix = bgm + sfx
    fi, fo = int(0.18 * SR), int(2.0 * SR)
    mix[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    mix[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
    mix = np.tanh(mix * 1.18)
    peak = float(np.max(np.abs(mix)))
    if peak > 1e-6:
        mix *= 0.90 / peak
    return mix.astype(np.float32)


def main() -> None:
    out_path = REPO_ROOT / "promo-video" / "public" / "audio" / "soundtrack.wav"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    audio = build_soundtrack()
    pcm16 = np.clip(np.round(audio * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm16.tobytes())
    rms_db = 20.0 * math.log10(float(np.sqrt(np.mean(audio * audio) + 1e-12)))
    peak_db = 20.0 * math.log10(float(np.max(np.abs(audio)) + 1e-12))
    print(f"Generated v2 soundtrack: {out_path} ({audio.shape[0]/SR:.2f}s, RMS={rms_db:.1f}dBFS, Peak={peak_db:.2f}dBFS)")


if __name__ == "__main__":
    main()
