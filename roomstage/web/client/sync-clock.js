'use strict';
/**
 * RoomStage Lite RobustClockFilter — Minimum-delay envelope & Theil-Sen drift ppm estimator.
 * Rejects Wi-Fi congestion RTT spikes so clock offset & drift remain sub-millisecond stable.
 */
((root) => {
  class RobustClockFilter {
    constructor(windowSize = 80, maxAgeMs = 60000) {
      this.windowSize = windowSize;
      this.maxAgeMs = maxAgeMs;
      this.samples = [];
      this.anchorT = 0;
      this.offsetMs = 0;
      this.driftPpm = 0;
      this.minRttMs = Infinity;
      this.jitterMs = 0;
      this.ready = false;
    }

    reset() {
      this.samples = [];
      this.anchorT = 0;
      this.offsetMs = 0;
      this.driftPpm = 0;
      this.minRttMs = Infinity;
      this.jitterMs = 0;
      this.ready = false;
    }

    observe(t0, t1, t2, t3) {
      if (![t0, t1, t2, t3].every(Number.isFinite) || t3 < t0 || t2 < t1) return false;
      const rtt = (t3 - t0) - (t2 - t1);
      if (rtt < -1 || rtt > 1500) return false;
      const cleanRtt = Math.max(0, rtt);
      const offset = ((t1 - t0) + (t2 - t3)) * 0.5;
      const midClient = 0.5 * (t0 + t3);

      this.samples.push({ clientMs: midClient, offsetMs: offset, rttMs: cleanRtt });
      if (this.samples.length > this.windowSize) this.samples.shift();
      while (this.samples.length && (midClient - this.samples[0].clientMs) > this.maxAgeMs) {
        this.samples.shift();
      }
      this._recompute();
      return this.ready;
    }

    _median(arr) {
      if (!arr.length) return 0;
      const s = [...arr].sort((a, b) => a - b);
      const mid = Math.floor(s.length / 2);
      return s.length % 2 ? s[mid] : 0.5 * (s[mid - 1] + s[mid]);
    }

    _percentile(sorted, p) {
      if (!sorted.length) return 0;
      const idx = (sorted.length - 1) * p;
      const lo = Math.floor(idx), hi = Math.ceil(idx);
      return sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
    }

    _recompute() {
      const n = this.samples.length;
      if (!n) { this.ready = false; return; }
      const rtts = this.samples.map(s => s.rttMs).sort((a, b) => a - b);
      this.minRttMs = rtts[0];
      const q25 = n >= 4 ? this._percentile(rtts, 0.25) : rtts[0];
      const q75 = n >= 4 ? this._percentile(rtts, 0.75) : rtts[rtts.length - 1];
      const iqr = Math.max(0, q75 - q25);
      this.jitterMs = Math.round(iqr * 100) / 100;

      const gate = this.minRttMs + Math.max(15, 2 * iqr);
      const ordered = [...this.samples].sort((a, b) => a.rttMs - b.rttMs);
      const keepN = Math.max(3, Math.ceil(n * 0.25));
      let best = ordered.slice(0, keepN).filter(s => s.rttMs <= gate);
      if (!best.length) best = ordered.slice(0, Math.min(3, n));
      best.sort((a, b) => a.clientMs - b.clientMs);

      const anchor = best[best.length - 1].clientMs;
      let driftSlope = 0;
      if (best.length >= 5 && (anchor - best[0].clientMs) >= 4000) {
        const slopes = [];
        for (let i = 0; i < best.length; i++) {
          for (let j = i + 1; j < best.length; j++) {
            const dx = best[j].clientMs - best[i].clientMs;
            if (dx >= 1000) slopes.push((best[j].offsetMs - best[i].offsetMs) / dx);
          }
        }
        if (slopes.length) {
          const raw = this._median(slopes);
          driftSlope = Math.max(-500e-6, Math.min(500e-6, raw));
        }
      }

      const residuals = best.map(s => s.offsetMs - driftSlope * (s.clientMs - anchor));
      this.anchorT = anchor;
      this.offsetMs = this._median(residuals);
      this.driftPpm = Math.round(driftSlope * 1e6 * 100) / 100;
      this.ready = n >= 3;
    }

    clientToHostMs(clientMs) {
      if (!this.ready) return clientMs + this.offsetMs;
      return clientMs + this.offsetMs + (this.driftPpm * 1e-6) * (clientMs - this.anchorT);
    }

    hostToClientMs(hostMs) {
      if (!this.ready) return hostMs - this.offsetMs;
      const s = this.driftPpm * 1e-6;
      return (hostMs - this.offsetMs + s * this.anchorT) / (1 + s);
    }
  }

  /**
   * Dual-zone PI playback rate controller used inside AudioWorklet & unit tests.
   * errMs = actualHostPlayMs - targetHostPlayMs
   *   errMs > 0 => playing too late => speed up slightly (rate > 1)
   *   errMs < 0 => playing too early => slow down slightly (rate < 1)
   */
  class PlayoutRateController {
    constructor() {
      this.integralMs = 0;
      this.rate = 1.0;
    }
    reset() {
      this.integralMs = 0;
      this.rate = 1.0;
    }
    step(errMs, dtSec = 128 / 48000) {
      if (Math.abs(errMs) > 40) {
        this.integralMs = 0;
        this.rate = 1.0;
        return { action: 'resync', rate: 1.0 };
      }
      if (Math.abs(errMs) <= 1.5) {
        this.integralMs *= 0.995;
        this.rate = 1.0 + Math.max(-0.002, Math.min(0.002, this.integralMs * 1e-5));
        return { action: 'deadband', rate: this.rate };
      }
      this.integralMs = Math.max(-50, Math.min(50, this.integralMs + errMs * dtSec));
      const corr = errMs * 0.00035 + this.integralMs * 0.00008;
      this.rate = Math.max(0.992, Math.min(1.008, 1.0 + corr));
      return { action: 'track', rate: this.rate };
    }
  }

  const exported = { RobustClockFilter, PlayoutRateController };
  root.RoomStageClock = exported;
  if (typeof module !== 'undefined' && module.exports) module.exports = exported;
})(typeof globalThis !== 'undefined' ? globalThis : window);
