<div align="center">

<img src="docs/assets/hero-banner.png" alt="RoomStage Lite" width="100%" />

<br />

# RoomStage Lite

**Turn your existing PC speakers, Bluetooth speakers, and spare phones into a sub-millisecond synchronized whole-home or 2.0 / 2.1 / 5.1 spatial audio system — with zero extra hardware.**

[简体中文](README.md) | [English](README_EN.md)

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-111111.svg?style=flat-square)](LICENSE)
[![CI](https://github.com/hatsunemikusss/RoomStage-Lite/actions/workflows/ci.yml/badge.svg)](https://github.com/hatsunemikusss/RoomStage-Lite/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/hatsunemikusss/RoomStage-Lite?style=flat-square&color=E1261C)](https://github.com/hatsunemikusss/RoomStage-Lite/releases)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-4a4a46.svg?style=flat-square)](#requirements)
[![Python](https://img.shields.io/badge/Python-3.12%2B-4a4a46.svg?style=flat-square)](#running-from-source)

</div>

---

## Feature Walkthrough

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/assets/demo-join.gif" alt="Multi-device selection and zero-install QR mobile join" width="100%" />
      <br />
      <sub><b>01 · Multi-Output Select &amp; Zero-Install QR Join</b><br />Check PC &amp; Bluetooth speakers to add them, scan the HTTPS QR code on any phone to join in seconds, with automatic VB-CABLE echo isolation</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/assets/demo-align.gif" alt="One-click acoustic calibration converging all devices" width="100%" />
      <br />
      <sub><b>02 · One-Click Acoustic Alignment, Zero Echo</b><br />Automatically measures real physical delay via PC or phone mic — absorbing 189 ms Bluetooth and mobile buffer offsets into one locked beat</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/assets/demo-spatial.gif" alt="Whole-home to 2.0 / 2.1 / 5.1 spatial stereo and pink noise dB matching" width="100%" />
      <br />
      <sub><b>03 · Whole-Home ↔ 2.0 / 2.1 / 5.1 Spatial &amp; Pink-Noise Trim</b><br />Single-stream LR24 crossover turns your PC into a subwoofer and phones into crisp L/R/surround satellites, balanced via alternating pink noise</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/assets/demo-mobile.gif" alt="Phone remote track control, master volume slider and lock-screen keep-alive" width="100%" />
      <br />
      <sub><b>04 · Wireless Speaker + Pocket Whole-Home Remote</b><br />Skip PC tracks, slide unified whole-home volume from the couch, and keep playing seamlessly with screen-lock background keep-alive</sub>
    </td>
  </tr>
</table>

---

## Live Hardware Screenshots

### Desktop Dashboard (PyWebView + System Tray)

<p align="center">
  <img src="docs/screenshots/dashboard-overview.png" alt="RoomStage Lite Overview Dashboard" width="100%" />
  <br />
  <sub><b>01 · Overview Console (LIVE)</b> — Unified <code>265.3 ms</code> common target, automatic VB-CABLE isolation, QR join, and synced media / master volume controls</sub>
</p>

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/dashboard-spatial.png" alt="Multi-Device Spatial Stereo Workbench" width="100%" />
      <br />
      <sub><b>Spatial Stereo Workbench</b><br />2.0 / 2.1 / 5.1 presets, LR24 crossover, pink-noise dB matching &amp; 2D stage map</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/dashboard-telemetry.png" alt="Live Network Verification and Drift Monitor" width="100%" />
      <br />
      <sub><b>04 · Live Telemetry &amp; Drift Monitor</b><br />Phone locked at <code>+1.3 ms</code> (<code>+0 ppm</code>), PC WASAPI at <code>+0.7 ms</code> (0 underruns)</sub>
    </td>
  </tr>
</table>

### Zero-Install Mobile Browser Client

<table>
  <tr>
    <td width="250" align="center" valign="middle">
      <img src="docs/screenshots/mobile-client.jpg" alt="RoomStage Lite Mobile Browser Client" width="230" />
    </td>
    <td valign="middle">
      <h4>Matching Swiss-Style Pocket Controller</h4>
      <ul>
        <li><b>Zero-Install Low-Latency Join</b>: Scan QR to launch <code>HTTPS · AudioWorklet</code> playback with <b>Background Keep-Alive</b> support for screen-lock &amp; background playback on iOS/Android.</li>
        <li><b>Live Spatial Role Badge</b>: Displays the device's assigned role (e.g. <code>L</code> / <code>R</code> / <code>SUB ≤120Hz</code>) right in the header for effortless speaker placement.</li>
        <li><b>Remote Media &amp; Master Volume</b>: Control host PC tracks (Play/Pause/Prev/Next) and unified whole-home volume directly from your phone.</li>
        <li><b>Real-Time Error Trace</b>: Live acoustic anchor (<code>+125.3 ms</code>) &amp; <code>±25 ms</code> drift sparkline (locked at <code>+1.0 ms</code>) plus one-tap per-device diagnostic log export/upload.</li>
      </ul>
    </td>
  </tr>
</table>

---

## Synchronization Architecture & Technical Deep Dive

Pure network audio streaming can only measure packet round-trip time (RTT); it cannot observe Bluetooth codec latency (120–260 ms), mobile browser/OS audio pipeline buffers, DAC hardware delay, or asymmetric Wi-Fi routes. **RoomStage Lite** solves both initial offset and long-duration clock drift with a **two-stage Acoustic-Anchored + Network-Locked** architecture:

```mermaid
flowchart LR
    SYS["Windows System Audio<br/>(VB-CABLE Isolated)"] --> CAP["WASAPI 48kHz Capture<br/>20ms Frames"]
    CAP --> RING["MasterTimeline Ring Buffer<br/>(4.0s Stereo 48kHz)"]

    RING --> LOCAL["Multi-Output Local WASAPI<br/>Per-Device Fractional Reader + PI"]
    RING --> ENC["0ms-Lookahead Encoder<br/>PCM16 / Stereo IMA-ADPCM"]
    ENC --> WS["LAN WSS / WS<br/>Host Master Timestamps"]

    WS --> CLK["Mobile Clock Engine<br/>Min-25% RTT + Theil-Sen<br/>+ Anchored Clock Bridge"]
    CLK --> WORKLET["AudioWorklet Thread<br/>Dual-Zone PI Resampler (±0.8%)"]

    LOCAL --> LR1["Local LR24 Crossover & dB Trim"]
    WORKLET --> LR2["Client LR24 Crossover & dB Trim"]

    MIC["Reference Mic<br/>(PC Mic / HTTPS Phone Mic)"] -. "ESS Log-Chirp + GCC-PHAT<br/>Measure Real Delay & Anchor Δ" .-> COORD["Global Sync Coordinator<br/>T_common = max(base) + margin"]
    COORD -. "Target Delay" .-> LOCAL
    COORD -. "Target Delay + Anchor Δ" .-> WORKLET
```

### 1. Unified-Path Pre-Playback Acoustic Calibration (ESS Log-Chirp + GCC-PHAT)

<p align="center">
  <img src="docs/assets/anim-acoustic-sync.svg" alt="Unified-Path Acoustic Calibration Animated Diagram" width="100%" />
</p>

Every playback endpoint carries opaque physical latency:

$$
T_{\text{physical}, i} = T_{\text{host-schedule}} + T_{\text{net-down}, i} + T_{\text{os-buf}, i} + T_{\text{bt/dac}, i} + T_{\text{air}, i}
$$

- **600–6000 Hz Exponential Sine Sweep (ESS Log-Chirp)**: Avoids room low-frequency modes and 50/60 Hz mains hum while preserving sharp temporal resolution.
- **Band-Limited GCC-PHAT + Direct-Sound First-Peak Lock**: Frequency-domain phase weighting sharpens the impulse peak, while an adaptive early-peak threshold locks onto the **direct arrival** even when strong wall/desk reflections exceed direct-path amplitude (`0.00 ms` error under strong simulated reflections).
- **Sub-Sample Parabolic Interpolation + Multi-Burst Median**: 3-point parabolic fitting achieves sub-sample accuracy at 48 kHz across multiple bursts per device with MAD spread confidence scoring.
- **Unified-Path Anchoring & Mic Latency Cancellation**: Calibration probes flow through the **exact same `MasterTimeline` → `WebSocket` → `AudioWorklet` playout pipeline** (using a fixed calibration delay $D_{\text{calib}}$). The hidden hardware/asymmetry anchor for each phone is solved algebraically as:

  $$
  \Delta_{\text{anchor}, i} = T_{\text{meas}, i} - D_{\text{calib}} - T_{\text{mic-base}}
  $$

  Because all endpoints share one reference microphone baseline $T_{\text{mic-base}}$ (either PC mic or HTTPS phone browser mic), the microphone's own latency cancels completely—and newly added devices can be calibrated individually without breaking existing alignment.

### 2. Long-Duration Drift Lock & Anchored `AudioWorklet` Playout

<p align="center">
  <img src="docs/assets/anim-drift-and-spatial.svg" alt="Anchored Drift Lock and Bit-Exact LR24 Crossover Animated Diagram" width="100%" />
</p>

Crystal oscillators across PCs, Bluetooth speakers, and phones naturally differ by 10–100 ppm (drifting 36–360 ms per hour if uncorrected). RoomStage Lite keeps every endpoint locked within **±0.5–2.0 ms** over hours of playback:

1. **Min-25% RTT Envelope + Theil-Sen Drift Filter**: Discards Wi-Fi congestion spikes by keeping only the lowest-RTT quartile in the sliding window and estimating relative clock skew via robust non-parametric Theil-Sen regression (`-0.155 ms` error under 25% injected 35–115 ms congestion bursts).
2. **Current-Time Anchored Clock Bridge**: Dynamically anchors `AudioContext.currentTime` to the filtered live host clock at *present time* rather than extrapolating from session start—eliminating long-session sawtooth drift and hard resync jumps (**`0.1577 ms` max error** across a simulated 1-hour session).
3. **Dual-Zone Pitch-Transparent PI Micro-Resampling**: Both the phone `AudioWorklet` (±0.8% rate trim) and each local Windows WASAPI output (±0.5% fractional reader) smoothly absorb jitter and crystal skew without audible pitch shifts or frame drops.
4. **Global Common Target $T_{\text{common}}$**: Dynamically aligns all devices to $T_{\text{common}} = \max_i(T_{\text{base}, i}) + M_{\text{safety}}$ (default 60 ms headroom).

### 3. Zero-Bandwidth-Overhead Bit-Exact LR24 Spatial Crossover & Loudness Matching

- **Single Stereo Stream, Per-Device Local DSP**: Switching between **Whole-Home Stereo** (`ALL FULL`) and **Multi-Device Spatial Stereo** (`2.0 / 2.1 / 3.0 / 4.0 / 5.1` across `L / R / SUB / C / SL / SR / FULL`) adds **zero extra LAN bandwidth and zero extra latency**.
- **Sample-Identical Python ↔ JS LR24 (24 dB/oct)**: Both desktop WASAPI outputs (`spatial_dsp.py`) and mobile players (`audio-worklet.js` / `fallback-player.js`) implement identical cascaded $Q = \sqrt{0.5}$ Linkwitz-Riley 4th-order filters (`0.00e+0` max sample error between Python and JS), ensuring phase-coherent summing at the crossover (`60–200 Hz`) between a PC subwoofer and mobile satellites.
- **Equal-RMS Pink Noise Loudness Matching**: Built-in alternating band-limited pink noise (`L ↔ R` and `SUB ↔ Satellites`) paired with `-12.0 to +6.0 dB` per-device loudness trims balances speakers of wildly different sensitivities.
- **0 ms-Lookahead Stateless Stereo IMA-ADPCM**: Optional 4:1 compression (bit-exact Python encoder ↔ JS decoder, SNR > 35 dB) cuts LAN Wi-Fi traffic by 75% with zero frame-loss propagation.

### Verified Engineering Benchmarks

| Verification Area | Measured Result | Test Suite |
| :--- | :--- | :--- |
| **Acoustic Alignment (Noise + Reflections)** | `< 0.35 ms` noisy error; **`0.00 ms`** under strong reflections | `tests/test_acoustic_dsp.py` |
| **Bluetooth × Wi-Fi Asymmetry Matrix** | **`< 0.25 ms`** $\Delta_{\text{anchor}}$ residual across 9 scenarios | `tests/test_sync_math.py` |
| **Burst-Congestion Clock Filter** | **`-0.155 ms`** error under 25% 35–115 ms bursts | `tests/test_js_sync.mjs` |
| **1-Hour Anchored Clock Bridge** | **`0.1577 ms`** max error over 3600 s | `tests/test_js_sync.mjs` |
| **Python ↔ JS LR24 Parity** | **`0.00e+0`** max sample delta; `< -120 dB` L/R crosstalk | `tests/test_spatial_dsp.py` & `test_js_sync.mjs` |
| **Live Hardware Run (Screenshots Above)** | iPhone `AudioWorklet` **`+0.7 to +1.4 ms`** (`+0 ppm`); PC WASAPI **`+0.7 ms`** (`0` underruns) | Live Telemetry Dashboard |

---

## Key Features

- **Hybrid PC + Zero-Install Phone Matrix**: Simultaneously drive multiple Windows WASAPI render endpoints alongside multiple iOS/Android phones joined via QR code.
- **Per-Device Acoustic Workbench**: Calibrate all devices, a subset, or a single newly added device against a shared microphone baseline; verify by ear with 3-beat sync clicks and per-device test tones.
- **Spatial Stereo & Loudness Calibration**: `2.0 / 2.1 / 3.0 / 4.0 / Dual Stereo / 5.1` presets, instant `L ↔ R` swap, 2D live stage map, channel sweep, and continuous equal-RMS pink noise dB matching.
- **Swiss International UI & Media Remote**: Desktop PyWebView + system tray + matching pocket mobile client with synced **Global Master Volume** and **Windows Now-Playing Media Controls** (GSMTC + media-key fallback).
- **Safe VB-CABLE Auto-Detection, Route Guard & Diagnostics**: Automatically detects whether VB-CABLE is installed on startup (showing a guided install & re-check banner if missing), isolates Windows default output during broadcast, and restores the original speaker on stop, exit, or crash recovery; supports session-scoped logs, native Windows "Save As" (`.log / .zip / .json`), and single-device phone log export/upload.

---

## Quick Start (Windows Portable Release)

1. Download the latest `RoomStage-Lite-v1.0.0-win64.zip` from [**Releases**](https://github.com/hatsunemikusss/RoomStage-Lite/releases) and extract it.
2. Install the free [VB-Audio Virtual Cable](https://vb-audio.com/Cable/) driver (recommended for echo-free Windows system audio loopback; the app also auto-detects it on startup).
3. Launch `RoomStageLite.exe`:
   - Select your local PC outputs and scan the **HTTPS QR code** on your phones (tap **Start Listening**).
   - Click **One-Click Acoustic Calibration** to measure real physical delays.
   - Click **Start Sync Playback** and enjoy whole-home or multi-device spatial stereo!

> If LAN phones cannot reach the page, right-click `scripts\allow-firewall.ps1` and **Run as Administrator** to allow inbound ports `8443/8080` on Windows Private networks only.

---

## Running from Source

### Requirements
- Windows 10 / 11 (x64)
- Python 3.12+
- Node.js 20+ (for JS sync & LR24 parity tests)

```powershell
git clone https://github.com/hatsunemikusss/RoomStage-Lite.git
cd RoomStage-Lite

python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# Launch desktop window + tray (or double-click run.bat)
.\.venv\Scripts\python main.py

# Browser-only mode
.\.venv\Scripts\python main.py --browser
```

### Tests & Local Packaging

```powershell
# Run 51 Python unit & protocol integration tests
.\.venv\Scripts\python -m pytest -v tests/

# Run JS clock filter, ADPCM, 1-hour anchor, and Python<->JS LR24 bit-exact parity tests
node tests/test_js_sync.mjs

# Build Windows portable ZIP + SHA256
powershell -ExecutionPolicy Bypass -File .\scripts\build-release.ps1 -Version v1.0.0
```

---

## Acknowledgments

RoomStage Lite is an independent open-source implementation inspired by the design philosophies of:

- [DormCast](https://github.com/DrivingGodJ/DormCast) — for the virtual-cable isolation and zero-install LAN mobile browser join experience;
- [VoiceSpreader](https://voicespreader.mysheet.xyz/) — for multi-output local playback and pre-playback acoustic calibration concepts.

---

## License

Licensed under the [**GNU General Public License v3.0 (GPL-3.0)**](LICENSE).
