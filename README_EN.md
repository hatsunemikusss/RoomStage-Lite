<div align="center">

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

## Overview

**RoomStage Lite** (*全屋声场青春版*) is a local-first, zero-cloud Windows multi-device audio synchronization and spatial playback suite. It combines:

1. **Unified-Path Pre-Playback Acoustic Calibration (ESS Log-Chirp + GCC-PHAT)**: Before playback starts, every PC output, Bluetooth speaker, and LAN mobile browser plays sweep probes through the *exact same live playout pipeline*, measured by either a PC microphone or a phone browser microphone. This algebraically cancels DAC latency, Bluetooth codec delay, Wi-Fi asymmetry, and microphone latency.
2. **Real-Time Network Clock Verification & Drift Lock**: Phones run a minimum-RTT envelope + Theil-Sen drift filter, a current-time anchored clock bridge (preventing long-session drift jumps), and an `AudioWorklet` dual-zone PI micro-resampler (±0.8% inaudible pitch-transparent rate tracking) for ±1–2 ms long-duration stability.
3. **Whole-Home Stereo & Multi-Device Spatial Modes**: Switch live without interrupting playback between **Whole-Home Stereo** (all devices play full L+R) and **Multi-Device Spatial Stereo** (`2.0 L/R`, `2.1 L/R/SUB`, `3.0 L/C/R`, `4.0 Surround`, `5.1 Cinema`, or custom per-device roles) powered by sample-identical Python/JS **4th-order Linkwitz-Riley (LR24, 24 dB/oct)** phase-coherent crossovers and **equal-RMS band-limited pink noise loudness matching** (`-12.0 to +6.0 dB` per device).

---

## Key Features

- **Hybrid PC + Zero-Install Phone Matrix**: Simultaneously drive multiple Windows WASAPI render endpoints (onboard speakers, Bluetooth speakers, headphones, HDMI audio) alongside multiple iOS/Android phones joined via QR code in any modern browser.
- **Per-Device Acoustic Workbench**: Calibrate all devices at once, a selected subset, or a single device against a shared microphone baseline; verify alignment by ear with 3-beat full-matrix verification clicks and single-device test tones.
- **Spatial Channel Splitting & LR24 Crossover**: Supports `L`, `R`, `SUB`, `C`, `SL`, `SR`, and `FULL` roles with adjustable `60–200 Hz` LR24 crossover, optional satellite high-pass filtering, instant `L ↔ R` swap, interactive 2D soundstage map, and automatic DSP bypass during calibration.
- **Channel Test & dB Loudness Calibration**: One-shot `L / R / SUB / C / SL·SR` checks, full sweep, and continuous alternating equal-RMS pink noise (`L ↔ R` and `SUB ↔ Satellites`) paired with per-device `-12.0 ~ +6.0 dB` loudness trims.
- **Swiss International Style UI & Media Remote**: Clean desktop PyWebView + system tray dashboard and matching pocket mobile client featuring synced **Global Master Volume** and **Windows Now-Playing Media Controls** (GSMTC + media-key fallback for Chrome, Edge, Spotify, Apple Music, NetEase, QQ Music, PotPlayer, etc.).
- **Safe VB-CABLE Auto-Detection, Route Guard & Diagnostics**: Automatically detects whether VB-CABLE is installed on startup (showing a guided install & re-check banner if missing), isolates Windows default output during broadcast, and restores the original speaker on stop, exit, or crash recovery; supports session-scoped logs, native Windows "Save As" (`.log / .zip / .json`), and single-device phone log export/upload.

---

## Quick Start (Windows Portable Release)

1. Download the latest `RoomStage-Lite-v1.0.0-win64.zip` from [**Releases**](https://github.com/hatsunemikusss/RoomStage-Lite/releases) and extract it.
2. Install the free [VB-Audio Virtual Cable](https://vb-audio.com/Cable/) driver (recommended for echo-free Windows system audio loopback).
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
# Run 49 Python unit & protocol integration tests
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
