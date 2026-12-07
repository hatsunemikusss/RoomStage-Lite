'use strict';
/**
 * HTTP non-secure context fallback scheduler (when AudioWorklet is unavailable).
 * Uses scheduled AudioBufferSourceNode chunks aligned to host timeline + micro playbackRate.
 */
((root) => {
  const INDEX_TABLE = new Int8Array([-1, -1, -1, -1, 2, 4, 6, 8, -1, -1, -1, -1, 2, 4, 6, 8]);
  const STEP_TABLE = new Int16Array([
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
    337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
    2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
    15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767
  ]);

  function decodeAdpcmChan(pred, idx, bytes, offset, n, out) {
    let p = pred, i0 = idx;
    out[0] = p / 32768.0;
    for (let i = 1; i < n; i++) {
      const j = i - 1;
      const b = bytes[offset + (j >> 1)];
      const nib = (j & 1) === 0 ? (b & 0x0f) : ((b >> 4) & 0x0f);
      const step = STEP_TABLE[i0];
      let d = step >> 3;
      if (nib & 4) d += step;
      if (nib & 2) d += step >> 1;
      if (nib & 1) d += step >> 2;
      p = (nib & 8) ? (p - d) : (p + d);
      p = Math.max(-32768, Math.min(32767, p));
      out[i] = p / 32768.0;
      i0 = Math.max(0, Math.min(88, i0 + INDEX_TABLE[nib]));
    }
  }

  function makeBiquad(type, cutoffHz, sr) {
    const safeSr = Math.max(8000, sr);
    const fc = Math.max(20, Math.min(safeSr * 0.45, cutoffHz));
    const w0 = (2 * Math.PI * fc) / safeSr;
    const cosW0 = Math.cos(w0);
    const sinW0 = Math.sin(w0);
    const alpha = sinW0 / (2 * Math.SQRT1_2);
    const a0 = 1 + alpha;
    const b0 = (type === 'lowpass' ? (1 - cosW0) * 0.5 : (1 + cosW0) * 0.5) / a0;
    const b1 = (type === 'lowpass' ? (1 - cosW0) : -(1 + cosW0)) / a0;
    return { b0, b1, b2: b0, a1: (-2 * cosW0) / a0, a2: (1 - alpha) / a0, z1: 0, z2: 0 };
  }

  function buildFallbackSpatialStages(mode, role, hasSub, crossoverHz, satelliteHpf, sr) {
    if (mode !== 'multi_stereo' || role === 'FULL') return [];
    const fc = Math.max(60, Math.min(200, crossoverHz || 120));
    if (role === 'SUB') return [makeBiquad('lowpass', fc, sr), makeBiquad('lowpass', fc, sr)];
    if (role === 'L' || role === 'R' || role === 'C') {
      return (hasSub && satelliteHpf) ? [makeBiquad('highpass', fc, sr), makeBiquad('highpass', fc, sr)] : [];
    }
    if (role === 'SL' || role === 'SR') {
      const hpFc = Math.max(120, (hasSub && satelliteHpf) ? fc : 120);
      return [makeBiquad('highpass', hpFc, sr), makeBiquad('highpass', hpFc, sr), makeBiquad('lowpass', 7500, sr)];
    }
    return [];
  }

  class FallbackScheduledPlayer {
    constructor(audioContext, destination, clockFilter, onProbeStarted) {
      this.ctx = audioContext;
      this.dest = destination;
      this.clock = clockFilter;
      this.onProbeStarted = onProbeStarted;
      this.commonTargetMs = 200;
      this.anchorOffsetMs = 0;
      this.manualTrimMs = 0;
      this.calibrating = false;
      this.spatialMode = 'whole_home';
      this.spatialRole = 'FULL';
      this.spatialHasSub = false;
      this.spatialCrossoverHz = 120;
      this.spatialSatHpf = true;
      this.spatialStages = [];
      this.nextTime = 0;
      this.probeNextTime = 0;
      this.ackedBursts = new Set();
      this.liveErrorMs = 0;
      this.headroomMs = 0;
      this.underrunCount = 0;
      this.resyncCount = 0;
    }

    setSyncParams({ commonTargetMs, anchorOffsetMs, manualTrimMs, calibrating }) {
      if (Number.isFinite(commonTargetMs)) this.commonTargetMs = commonTargetMs;
      if (Number.isFinite(anchorOffsetMs)) this.anchorOffsetMs = anchorOffsetMs;
      if (Number.isFinite(manualTrimMs)) this.manualTrimMs = manualTrimMs;
      if (typeof calibrating === 'boolean') this.calibrating = calibrating;
    }

    setSpatialConfig({ mode, role, hasSub, crossoverHz, satelliteHpf }) {
      const nextMode = mode === 'multi_stereo' ? 'multi_stereo' : 'whole_home';
      const nextRole = typeof role === 'string' ? role : 'FULL';
      const nextHasSub = Boolean(hasSub);
      const nextFc = Number.isFinite(crossoverHz) ? Math.max(60, Math.min(200, crossoverHz)) : 120;
      const nextHpf = typeof satelliteHpf === 'boolean' ? satelliteHpf : true;
      if (
        nextMode === this.spatialMode &&
        nextRole === this.spatialRole &&
        nextHasSub === this.spatialHasSub &&
        Math.abs(nextFc - this.spatialCrossoverHz) <= 0.25 &&
        nextHpf === this.spatialSatHpf
      ) {
        return;
      }
      this.spatialMode = nextMode;
      this.spatialRole = nextRole;
      this.spatialHasSub = nextHasSub;
      this.spatialCrossoverHz = nextFc;
      this.spatialSatHpf = nextHpf;
      this.spatialStages = buildFallbackSpatialStages(nextMode, nextRole, nextHasSub, nextFc, nextHpf, 48000);
    }

    reset() {
      this.nextTime = 0;
      this.probeNextTime = 0;
      this.ackedBursts.clear();
    }

    ingestPacket(arrayBuffer) {
      if (arrayBuffer.byteLength < 28) return;
      const view = new DataView(arrayBuffer);
      if (view.getUint16(0, true) !== 0x5357) return;
      const frameType = view.getUint8(2);
      const codec = view.getUint8(3);
      const capturePtsMs = view.getFloat64(8, true);
      const frameCount = view.getUint16(24, true);
      const burstId = view.getUint16(26, true);

      const buf = this.ctx.createBuffer(2, frameCount, 48000);
      const outL = buf.getChannelData(0);
      const outR = buf.getChannelData(1);

      if (codec === 1) {
        const lPred = view.getInt16(28, true), lIdx = view.getUint8(30);
        const rPred = view.getInt16(31, true), rIdx = view.getUint8(33);
        const n = view.getUint16(34, true);
        const cb = Math.floor(n / 2);
        const bytes = new Uint8Array(arrayBuffer, 36);
        decodeAdpcmChan(lPred, lIdx, bytes, 0, n, outL);
        decodeAdpcmChan(rPred, rIdx, bytes, cb, n, outR);
      } else {
        const pcm = new Int16Array(arrayBuffer, 28, frameCount * 2);
        for (let i = 0; i < frameCount; i++) {
          outL[i] = pcm[i * 2] / 32768.0;
          outR[i] = pcm[i * 2 + 1] / 32768.0;
        }
      }

      if (frameType !== 2 && !this.calibrating && this.spatialMode === 'multi_stereo' && this.spatialRole !== 'FULL') {
        const role = this.spatialRole;
        const stages = this.spatialStages;
        for (let i = 0; i < frameCount; i++) {
          const l = outL[i];
          const r = outR[i];
          let mono;
          if (role === 'L') mono = l;
          else if (role === 'R') mono = r;
          else if (role === 'SUB' || role === 'C') mono = 0.5 * (l + r);
          else if (role === 'SL') mono = 0.78 * l - 0.48 * r;
          else if (role === 'SR') mono = 0.78 * r - 0.48 * l;
          else mono = 0.5 * (l + r);

          for (let k = 0; k < stages.length; k++) {
            const s = stages[k];
            const y = s.b0 * mono + s.z1;
            s.z1 = s.b1 * mono - s.a1 * y + s.z2;
            s.z2 = s.b2 * mono - s.a2 * y;
            mono = y;
          }
          if (mono > 4.0) mono = 4.0;
          else if (mono < -4.0) mono = -4.0;
          outL[i] = mono;
          outR[i] = mono;
        }
      }

      const src = this.ctx.createBufferSource();
      src.buffer = buf;
      src.connect(this.dest);

      const nowCtx = this.ctx.currentTime;
      if (frameType === 2) {
        const startAt = Math.max(nowCtx + 0.015, this.probeNextTime);
        src.start(startAt);
        this.probeNextTime = startAt + buf.duration;
        if (!this.ackedBursts.has(burstId)) {
          this.ackedBursts.add(burstId);
          const nowPerf = performance.now();
          const playPerf = nowPerf + (startAt - nowCtx) * 1000;
          const playHost = this.clock.ready ? this.clock.clientToHostMs(playPerf) : null;
          this.onProbeStarted?.({ burstId, emitHostMs: capturePtsMs, workletHostMs: playHost });
        }
        return;
      }

      if (!this.clock.ready) return;
      const targetHostMs = capturePtsMs + this.commonTargetMs - this.anchorOffsetMs + this.manualTrimMs;
      const targetClientMs = this.clock.hostToClientMs(targetHostMs);
      const deltaMs = targetClientMs - performance.now();
      const targetCtx = nowCtx + deltaMs / 1000.0;

      if (targetCtx < nowCtx - 0.01) {
        if (this.calibrating) {
          const startAt = Math.max(nowCtx + 0.01, this.nextTime || 0);
          src.start(startAt);
          this.nextTime = startAt + buf.duration;
          return;
        }
        this.underrunCount++;
        return;
      }

      if (!this.nextTime || Math.abs(this.nextTime - targetCtx) > 0.04) {
        this.nextTime = Math.max(nowCtx + 0.01, targetCtx);
        this.resyncCount++;
      }

      const errMs = (this.nextTime - targetCtx) * 1000.0;
      this.liveErrorMs = errMs;
      this.headroomMs = Math.max(0, (this.nextTime - nowCtx) * 1000.0);

      let rate = 1.0;
      if (Math.abs(errMs) > 2.0) {
        rate = Math.max(0.992, Math.min(1.008, 1.0 + errMs * 0.0004));
      }
      src.playbackRate.value = rate;
      src.start(this.nextTime);
      this.nextTime += buf.duration / rate;
    }

    getTelemetry() {
      return {
        liveErrorMs: this.liveErrorMs,
        ratePpm: 0,
        bufferHeadroomMs: this.headroomMs,
        underrunCount: this.underrunCount,
        resyncCount: this.resyncCount,
      };
    }
  }

  root.RoomStageFallbackPlayer = FallbackScheduledPlayer;
})(window);
