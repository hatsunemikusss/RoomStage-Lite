# Changelog

All notable changes to **RoomStage Lite (全屋声场青春版)** will be documented in this file.

## [1.0.0] - 2026-12-01

### Added
- **Unified-Path Acoustic Calibration**: Pre-playback ESS Log-Chirp + GCC-PHAT acoustic delay measurement with direct-path reflection rejection, supporting both PC local microphones and HTTPS phone browser microphones, all-device / subset / solo calibration, 3-beat sync verification clicks, and single-device test tones.
- **Deterministic LAN Sync Engine**: Multi-output Windows WASAPI engine (single-threaded COM actor), VB-CABLE default output route guard with crash recovery, 48kHz Int16 PCM & stateless 4:1 Stereo IMA-ADPCM streaming, current-time anchored AudioWorklet clock bridge, and dual-zone PI micro-resampling.
- **Whole-Home & Multi-Device Spatial Stereo Modes**: Live switching between Whole-Home Stereo (`FULL`) and Multi-Device Spatial Stereo (`L`, `R`, `SUB`, `C`, `SL`, `SR`, `FULL`) with smart presets (`2.0`, `2.1`, `3.0`, `4.0`, `Dual Stereo`, `5.1`), `L ↔ R` swap, interactive 2D Swiss soundstage map, and bit-exact Python/JS phase-matched 4th-order Linkwitz-Riley (LR24) crossover (`60–200 Hz`) with optional satellite high-pass filtering.
- **Channel Test & dB Loudness Calibration**: Interactive `L / R / SUB / C / SL·SR` channel tests, full sweep, and continuous equal-RMS band-limited pink noise (`L ↔ R` and `SUB ↔ Satellites`) paired with per-device `-12.0 ~ +6.0 dB` loudness trim sliders.
- **Swiss International Style Desktop & Mobile UI**: PyWebView desktop console with system tray, dedicated connected device mixer, unified global master volume, and Windows Now-Playing GSMTC media controls (`Prev / Play-Pause / Next`) on both desktop and phone.
- **Session Diagnostics & Packaging**: Overwrite-on-launch session logging, native Windows Save-As export (`.log / .zip / .json`), single-device phone log export/upload, PyInstaller Windows x64 portable ZIP build script, and GitHub Actions CI & automated Release workflows.
