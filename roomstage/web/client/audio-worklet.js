'use strict';
/**
 * RoomStage Lite deterministic AudioWorklet playout processor.
 * - Decodes PCM16 & stateless per-frame Stereo IMA-ADPCM (matches roomstage/audio/adpcm.py).
 * - Schedules playback by exact host timeline timestamp anchored to Stage-1 acoustic calibration.
 * - Dual-zone PI micro-resampling (±0.8%) eliminates Wi-Fi jitter & crystal drift inaudibly.
 * - Dedicated low-latency calibration burst FIFO with exact sample-0 playback acknowledgement.
 */

const INDEX_TABLE = new Int8Array([-1, -1, -1, -1, 2, 4, 6, 8, -1, -1, -1, -1, 2, 4, 6, 8]);
const STEP_TABLE = new Int16Array([
  7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
  50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
  337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
  2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
  15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767
]);

function decodeAdpcmChannel(pred, index, bytes, offset, n, outFloat) {
  let predictor = pred;
  let idx = index;
  outFloat[0] = predictor / 32768.0;
  for (let i = 1; i < n; i++) {
    const j = i - 1;
    const b = bytes[offset + (j >> 1)];
    const nibble = (j & 1) === 0 ? (b & 0x0f) : ((b >> 4) & 0x0f);
    const step = STEP_TABLE[idx];
    let vpdiff = step >> 3;
    if (nibble & 4) vpdiff += step;
    if (nibble & 2) vpdiff += step >> 1;
    if (nibble & 1) vpdiff += step >> 2;
    predictor = (nibble & 8) ? (predictor - vpdiff) : (predictor + vpdiff);
    if (predictor > 32767) predictor = 32767;
    else if (predictor < -32768) predictor = -32768;
    outFloat[i] = predictor / 32768.0;
    idx += INDEX_TABLE[nibble];
    if (idx < 0) idx = 0;
    else if (idx > 88) idx = 88;
  }
}

const BUTTERWORTH_Q = Math.SQRT1_2;

function computeBiquadCoeffs(type, cutoffHz, sr, q = BUTTERWORTH_Q) {
  const safeSr = Math.max(8000, sr);
  const fc = Math.max(20, Math.min(safeSr * 0.45, cutoffHz));
  const w0 = (2 * Math.PI * fc) / safeSr;
  const cosW0 = Math.cos(w0);
  const sinW0 = Math.sin(w0);
  const alpha = sinW0 / (2 * q);
  const a0 = 1 + alpha;
  let b0, b1, b2;
  if (type === 'lowpass') {
    b0 = ((1 - cosW0) * 0.5) / a0;
    b1 = (1 - cosW0) / a0;
    b2 = b0;
  } else {
    b0 = ((1 + cosW0) * 0.5) / a0;
    b1 = -(1 + cosW0) / a0;
    b2 = b0;
  }
  const a1 = (-2 * cosW0) / a0;
  const a2 = (1 - alpha) / a0;
  return { b0, b1, b2, a1, a2, z1: 0, z2: 0 };
}

function buildSpatialStages(mode, role, hasSub, crossoverHz, satelliteHpf, sr) {
  if (mode !== 'multi_stereo' || role === 'FULL') return [];
  const fc = Math.max(60, Math.min(200, crossoverHz || 120));
  if (role === 'SUB') {
    return [
      computeBiquadCoeffs('lowpass', fc, sr),
      computeBiquadCoeffs('lowpass', fc, sr),
    ];
  }
  if (role === 'L' || role === 'R' || role === 'C') {
    if (hasSub && satelliteHpf) {
      return [
        computeBiquadCoeffs('highpass', fc, sr),
        computeBiquadCoeffs('highpass', fc, sr),
      ];
    }
    return [];
  }
  if (role === 'SL' || role === 'SR') {
    const hpFc = Math.max(120, (hasSub && satelliteHpf) ? fc : 120);
    return [
      computeBiquadCoeffs('highpass', hpFc, sr),
      computeBiquadCoeffs('highpass', hpFc, sr),
      computeBiquadCoeffs('lowpass', 7500, sr),
    ];
  }
  return [];
}

function processBiquadChain(stages, x) {
  let y = x;
  for (let k = 0; k < stages.length; k++) {
    const s = stages[k];
    const out = s.b0 * y + s.z1;
    s.z1 = s.b1 * y - s.a1 * out + s.z2;
    s.z2 = s.b2 * y - s.a2 * out;
    y = out;
  }
  return y;
}

class RoomStagePlayoutProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.srcRate = 48000;
    this.capacity = this.srcRate * 4; // 4 seconds ring buffer
    this.ringL = new Float32Array(this.capacity);
    this.ringR = new Float32Array(this.capacity);

    this.hasTimeline = false;
    this.writeSampleIdx = 0;     // latest sample_index + frame_count written
    this.oldestSampleIdx = 0;
    this.refSampleIdx = 0;       // sample_index of last written packet start
    this.refCaptureHostMs = 0;   // host capture_pts_ms at refSampleIdx

    this.readPos = 0;            // fractional sample_index currently playing
    this.hasReadPos = false;

    // Sync target & clock mapping updated from main thread
    this.commonTargetMs = 200;
    this.anchorOffsetMs = 0;
    this.manualTrimMs = 0;
    this.calibrating = false;
    this.clockReady = false;
    this.ctxAnchorSec = 0;       // currentTime at last clock anchor
    this.hostAtAnchorMs = 0;     // host_ms = hostAtAnchorMs + (currentTime - ctxAnchorSec) * 1000 * (1 + drift)
    this.driftSlope = 0;

    // PI controller state
    this.integralMs = 0;
    this.rate = 1.0;
    this.liveErrorMs = 0;
    this.bufferHeadroomMs = 0;
    this.underrunCount = 0;
    this.resyncCount = 0;
    this.fadeRemaining = 0;
    this.fadeTotal = 0;

    // Spatial playback mode & LR24 crossover state (matches roomstage/audio/spatial_dsp.py)
    this.spatialMode = 'whole_home';
    this.spatialRole = 'FULL';
    this.spatialHasSub = false;
    this.spatialCrossoverHz = 120;
    this.spatialSatHpf = true;
    this.spatialStages = [];

    // Calibration probe FIFO (bypasses music timeline during acoustic sweep)
    this.probeChunks = [];
    this.activeProbe = null;
    this.activeProbeOffset = 0;
    this.ackedBursts = new Set();

    this.lastTelemetryTime = 0;

    this.port.onmessage = (e) => this._onMessage(e.data);
  }

  _onMessage(msg) {
    if (!msg) return;
    if (msg.type === 'clock') {
      this.clockReady = msg.ready === true;
      if (Number.isFinite(msg.hostAtAnchorMs) && Number.isFinite(msg.ctxAnchorSec)) {
        this.ctxAnchorSec = msg.ctxAnchorSec;
        this.hostAtAnchorMs = msg.hostAtAnchorMs;
      } else if (Number.isFinite(msg.hostAtCtxZeroMs)) {
        this.ctxAnchorSec = 0;
        this.hostAtAnchorMs = msg.hostAtCtxZeroMs;
      }
      this.driftSlope = msg.driftSlope || 0;
      return;
    }
    if (msg.type === 'sync-params') {
      if (Number.isFinite(msg.commonTargetMs)) this.commonTargetMs = msg.commonTargetMs;
      if (Number.isFinite(msg.anchorOffsetMs)) this.anchorOffsetMs = msg.anchorOffsetMs;
      if (Number.isFinite(msg.manualTrimMs)) this.manualTrimMs = msg.manualTrimMs;
      if (typeof msg.calibrating === 'boolean') this.calibrating = msg.calibrating;
      return;
    }
    if (msg.type === 'spatial-config') {
      const nextMode = msg.mode === 'multi_stereo' ? 'multi_stereo' : 'whole_home';
      const nextRole = typeof msg.role === 'string' ? msg.role : 'FULL';
      const nextHasSub = Boolean(msg.hasSub);
      const nextFc = Number.isFinite(msg.crossoverHz) ? Math.max(60, Math.min(200, msg.crossoverHz)) : 120;
      const nextHpf = typeof msg.satelliteHpf === 'boolean' ? msg.satelliteHpf : true;
      const changed = (
        nextMode !== this.spatialMode ||
        nextRole !== this.spatialRole ||
        nextHasSub !== this.spatialHasSub ||
        Math.abs(nextFc - this.spatialCrossoverHz) > 0.25 ||
        nextHpf !== this.spatialSatHpf
      );
      if (changed) {
        this.spatialMode = nextMode;
        this.spatialRole = nextRole;
        this.spatialHasSub = nextHasSub;
        this.spatialCrossoverHz = nextFc;
        this.spatialSatHpf = nextHpf;
        this.spatialStages = buildSpatialStages(nextMode, nextRole, nextHasSub, nextFc, nextHpf, sampleRate);
        this.fadeTotal = Math.max(1, Math.round(sampleRate * 0.010));
        this.fadeRemaining = this.fadeTotal;
      }
      return;
    }
    if (msg.type === 'reset') {
      this.hasTimeline = false;
      this.hasReadPos = false;
      this.integralMs = 0;
      this.rate = 1.0;
      this.probeChunks = [];
      this.activeProbe = null;
      this.ackedBursts.clear();
      return;
    }
    if (msg.type === 'packet') {
      this._ingestPacket(msg.buffer);
    }
  }

  _ingestPacket(arrayBuffer) {
    const view = new DataView(arrayBuffer);
    if (arrayBuffer.byteLength < 28) return;
    const magic = view.getUint16(0, true);
    if (magic !== 0x5357) return;

    const frameType = view.getUint8(2);
    const codec = view.getUint8(3);
    const capturePtsMs = view.getFloat64(8, true);
    // Read uint64 sample_index safely within JS safe integer range
    const sLo = view.getUint32(16, true);
    const sHi = view.getUint32(20, true);
    const sampleIdx = sHi * 4294967296 + sLo;
    const frameCount = view.getUint16(24, true);
    const burstId = view.getUint16(26, true);

    const left = new Float32Array(frameCount);
    const right = new Float32Array(frameCount);

    if (codec === 1) {
      // Stateless Stereo IMA-ADPCM
      const lPred = view.getInt16(28, true);
      const lIdx = view.getUint8(30);
      const rPred = view.getInt16(31, true);
      const rIdx = view.getUint8(33);
      const n = view.getUint16(34, true);
      const chanBytes = Math.floor(n / 2);
      const bytes = new Uint8Array(arrayBuffer, 36);
      decodeAdpcmChannel(lPred, lIdx, bytes, 0, n, left);
      decodeAdpcmChannel(rPred, rIdx, bytes, chanBytes, n, right);
    } else {
      // Interleaved Int16 Stereo PCM
      const pcm = new Int16Array(arrayBuffer, 28, frameCount * 2);
      for (let i = 0; i < frameCount; i++) {
        left[i] = pcm[i * 2] / 32768.0;
        right[i] = pcm[i * 2 + 1] / 32768.0;
      }
    }

    if (frameType === 2) {
      // Acoustic Calibration Probe: queue for immediate direct playout
      this.probeChunks.push({ left, right, burstId, emitHostMs: capturePtsMs });
      return;
    }

    // Normal playback frame: write into circular buffer indexed by sampleIdx
    const cap = this.capacity;
    if (!this.hasTimeline || sampleIdx < this.oldestSampleIdx || sampleIdx > this.writeSampleIdx + cap) {
      this.ringL.fill(0);
      this.ringR.fill(0);
      this.oldestSampleIdx = sampleIdx;
      this.writeSampleIdx = sampleIdx;
      this.refSampleIdx = sampleIdx;
      this.refCaptureHostMs = capturePtsMs;
      this.hasTimeline = true;
      this.hasReadPos = false;
    } else {
      // Smooth (sampleIdx <-> capturePtsMs) mapping to eliminate residual timestamp jitter
      const predictedMs = this.refCaptureHostMs + ((sampleIdx - this.refSampleIdx) / this.srcRate) * 1000.0;
      const err = capturePtsMs - predictedMs;
      if (Math.abs(err) > 120.0) {
        this.refCaptureHostMs = capturePtsMs;
      } else {
        this.refCaptureHostMs = predictedMs + 0.04 * err;
      }
      this.refSampleIdx = sampleIdx;
    }

    for (let i = 0; i < frameCount; i++) {
      const slot = (sampleIdx + i) % cap;
      this.ringL[slot] = left[i];
      this.ringR[slot] = right[i];
    }

    const endIdx = sampleIdx + frameCount;
    if (endIdx > this.writeSampleIdx) this.writeSampleIdx = endIdx;
    const minKeep = this.writeSampleIdx - cap + 4;
    if (this.oldestSampleIdx < minKeep) this.oldestSampleIdx = minKeep;
  }

  _currentHostMs() {
    return this.hostAtAnchorMs + (currentTime - this.ctxAnchorSec) * 1000.0 * (1.0 + this.driftSlope);
  }

  process(inputs, outputs) {
    const out = outputs[0];
    if (!out || !out.length) return true;
    const outL = out[0];
    const outR = out[1] || out[0];
    const n = outL.length;

    // 1. Calibration Probe Playout takes priority during pre-playback acoustic sweep
    if (this.activeProbe || this.probeChunks.length > 0) {
      let written = 0;
      while (written < n) {
        if (!this.activeProbe) {
          if (!this.probeChunks.length) break;
          this.activeProbe = this.probeChunks.shift();
          this.activeProbeOffset = 0;
          if (!this.ackedBursts.has(this.activeProbe.burstId)) {
            this.ackedBursts.add(this.activeProbe.burstId);
            const nowHost = this.clockReady ? this._currentHostMs() : null;
            this.port.postMessage({
              type: 'probe-started',
              burstId: this.activeProbe.burstId,
              emitHostMs: this.activeProbe.emitHostMs,
              workletHostMs: nowHost,
              ctxTime: currentTime,
            });
          }
        }
        const rem = this.activeProbe.left.length - this.activeProbeOffset;
        const take = Math.min(n - written, rem);
        for (let i = 0; i < take; i++) {
          outL[written + i] = this.activeProbe.left[this.activeProbeOffset + i];
          outR[written + i] = this.activeProbe.right[this.activeProbeOffset + i];
        }
        this.activeProbeOffset += take;
        written += take;
        if (this.activeProbeOffset >= this.activeProbe.left.length) {
          this.activeProbe = null;
          this.activeProbeOffset = 0;
        }
      }
      for (let i = written; i < n; i++) { outL[i] = 0; outR[i] = 0; }
      return true;
    }

    // 2. Normal Synchronized Playout
    if (!this.hasTimeline || !this.clockReady) {
      outL.fill(0);
      if (outR !== outL) outR.fill(0);
      return true;
    }

    const hostNowMs = this._currentHostMs();
    // Target sample_index whose acoustic output should hit the air RIGHT NOW:
    // t_play_host(s) = refCaptureHostMs + (s - refSampleIdx)/48 + commonTargetMs - anchorOffsetMs + manualTrimMs = hostNowMs
    const effectiveDelayMs = this.commonTargetMs - this.anchorOffsetMs + this.manualTrimMs;
    const targetSamplePos = this.refSampleIdx + (hostNowMs - effectiveDelayMs - this.refCaptureHostMs) * (this.srcRate / 1000.0);

    if (!this.hasReadPos) {
      if (targetSamplePos >= this.oldestSampleIdx && targetSamplePos < this.writeSampleIdx - 256) {
        this.readPos = targetSamplePos;
        this.hasReadPos = true;
        this.fadeTotal = Math.round(sampleRate * 0.015);
        this.fadeRemaining = this.fadeTotal;
      } else if (
        this.calibrating &&
        targetSamplePos >= this.writeSampleIdx - 256 &&
        this.writeSampleIdx - this.oldestSampleIdx >= 960
      ) {
        // Older iOS / slow-network safety net during calibration bursts: never stay completely silent
        this.readPos = Math.max(this.oldestSampleIdx, this.writeSampleIdx - 960);
        this.hasReadPos = true;
        this.fadeTotal = Math.round(sampleRate * 0.01);
        this.fadeRemaining = this.fadeTotal;
      } else {
        outL.fill(0);
        if (outR !== outL) outR.fill(0);
        return true;
      }
    }

    // If host broadcast paused/stopped (>120ms past newest packet), cleanly wait instead of spinning underrunCount
    if (this.readPos > this.writeSampleIdx + 5760) {
      this.hasReadPos = false;
      this.integralMs = 0;
      this.rate = 1.0;
      this.bufferHeadroomMs = 0;
      outL.fill(0);
      if (outR !== outL) outR.fill(0);
      return true;
    }

    // Error > 0 => readPos is behind targetSamplePos (too late) => speed up
    const errMs = (targetSamplePos - this.readPos) / (this.srcRate / 1000.0);
    this.liveErrorMs = errMs;
    this.bufferHeadroomMs = Math.max(0, (this.writeSampleIdx - this.readPos) / (this.srcRate / 1000.0));

    const nominalRatio = this.srcRate / sampleRate;
    let stepRate = nominalRatio;

    if (Math.abs(errMs) > 40.0) {
      if (targetSamplePos >= this.oldestSampleIdx && targetSamplePos < this.writeSampleIdx - 128) {
        this.readPos = targetSamplePos;
        this.integralMs = 0;
        this.rate = 1.0;
        this.resyncCount++;
        this.fadeTotal = Math.round(sampleRate * 0.015);
        this.fadeRemaining = this.fadeTotal;
      }
    } else if (Math.abs(errMs) <= 1.5) {
      this.integralMs *= 0.995;
      this.rate = 1.0 + Math.max(-0.002, Math.min(0.002, this.integralMs * 1e-5));
      stepRate = nominalRatio * this.rate;
    } else {
      const dtSec = n / sampleRate;
      this.integralMs = Math.max(-50, Math.min(50, this.integralMs + errMs * dtSec));
      const corr = errMs * 0.00035 + this.integralMs * 0.00008;
      this.rate = Math.max(0.992, Math.min(1.008, 1.0 + corr));
      stepRate = nominalRatio * this.rate;
    }

    const cap = this.capacity;
    const minIdx = this.oldestSampleIdx;
    const maxIdx = this.writeSampleIdx - 2;
    let hadUnderrun = false;
    const useSpatial = (!this.calibrating && this.spatialMode === 'multi_stereo' && this.spatialRole !== 'FULL');
    const role = this.spatialRole;
    const stages = this.spatialStages;

    for (let i = 0; i < n; i++) {
      const pos = this.readPos;
      if (pos >= minIdx && pos <= maxIdx) {
        const i0 = Math.floor(pos);
        const frac = pos - i0;
        const s0 = i0 % cap;
        const s1 = (i0 + 1) % cap;
        let l = this.ringL[s0] * (1 - frac) + this.ringL[s1] * frac;
        let r = this.ringR[s0] * (1 - frac) + this.ringR[s1] * frac;

        if (useSpatial) {
          let mono;
          if (role === 'L') mono = l;
          else if (role === 'R') mono = r;
          else if (role === 'SUB' || role === 'C') mono = 0.5 * (l + r);
          else if (role === 'SL') mono = 0.78 * l - 0.48 * r;
          else if (role === 'SR') mono = 0.78 * r - 0.48 * l;
          else mono = 0.5 * (l + r);

          if (stages.length) {
            mono = processBiquadChain(stages, mono);
          }
          if (mono > 1.0) mono = 1.0;
          else if (mono < -1.0) mono = -1.0;
          l = mono;
          r = mono;
        }

        if (this.fadeRemaining > 0) {
          const p = 1 - (this.fadeRemaining / this.fadeTotal);
          const gain = 0.5 - 0.5 * Math.cos(Math.PI * p);
          l *= gain;
          r *= gain;
          this.fadeRemaining--;
        }
        outL[i] = l;
        if (outR !== outL) outR[i] = r;
      } else {
        outL[i] = 0;
        if (outR !== outL) outR[i] = 0;
        hadUnderrun = true;
      }
      this.readPos += stepRate;
    }
    if (hadUnderrun) this.underrunCount++;

    if (currentTime - this.lastTelemetryTime >= 0.4) {
      this.lastTelemetryTime = currentTime;
      this.port.postMessage({
        type: 'telemetry',
        liveErrorMs: this.liveErrorMs,
        ratePpm: (this.rate - 1.0) * 1e6,
        bufferHeadroomMs: this.bufferHeadroomMs,
        underrunCount: this.underrunCount,
        resyncCount: this.resyncCount,
      });
    }
    return true;
  }
}

registerProcessor('roomstage-playout', RoomStagePlayoutProcessor);
