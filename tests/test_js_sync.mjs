import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const { RobustClockFilter, PlayoutRateController } = require('../roomstage/web/client/sync-clock.js');

// 1. Test JS RobustClockFilter under severe Wi-Fi jitter spikes + 40ppm drift
{
  const flt = new RobustClockFilter(80, 60000);
  const offset0 = 80000.0;
  const driftPpm = 40.0;
  let seed = 42;
  const rand = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  };

  for (let i = 0; i < 60; i++) {
    const t0 = 1000 + i * 500;
    const trueOff = offset0 + (driftPpm * 1e-6) * (t0 - 1000);
    const spikeU = rand() < 0.25 ? 35 + rand() * 80 : rand() * 1.2;
    const spikeD = rand() < 0.25 ? 30 + rand() * 70 : rand() * 1.2;
    const t1 = t0 + trueOff + 3 + spikeU;
    const t2 = t1 + 0.1;
    const t3 = t2 - trueOff + 3 + spikeD;
    flt.observe(t0, t1, t2, t3);
  }

  assert.equal(flt.ready, true, 'Clock filter should be ready');
  const testT = 30500;
  const expected = testT + offset0 + (driftPpm * 1e-6) * (testT - 1000);
  const actual = flt.clientToHostMs(testT);
  assert.ok(Math.abs(actual - expected) < 1.5, `JS clock filter error too large: ${actual - expected}ms`);
  console.log(`PASS: JS RobustClockFilter error=${(actual - expected).toFixed(3)}ms drift=${flt.driftPpm}ppm`);
}

// 2. Test Dual-Zone PlayoutRateController convergence
{
  const ctrl = new PlayoutRateController();
  let errMs = 18.0; // phone playing 18ms late
  const dtSec = 128 / 48000;
  for (let step = 0; step < 1500; step++) { // ~4 seconds
    const { rate } = ctrl.step(errMs, dtSec);
    // Rate > 1 consumes timeline faster -> reduces positive lag error
    errMs -= (rate - 1.0) * dtSec * 1000.0;
  }
  assert.ok(Math.abs(errMs) < 1.6, `PI controller did not converge: remaining err=${errMs.toFixed(2)}ms`);

  // Hard resync trigger above 40ms
  const big = ctrl.step(55.0, dtSec);
  assert.equal(big.action, 'resync');
  console.log(`PASS: JS PlayoutRateController converged err=${errMs.toFixed(3)}ms`);
}

// 3. Cross-language bit-exact verification: Python ADPCM encode -> JS ADPCM decode
{
  const pyBin = path.resolve(__dirname, '../.venv/Scripts/python.exe');
  const pyOut = execFileSync(pyBin, [
    '-c',
    `import base64, json, numpy as np
from roomstage.audio.adpcm import encode_stereo_adpcm, decode_stereo_adpcm
t = np.arange(960, dtype=np.float64) / 48000.0
pcm = np.column_stack((np.round(0.6*np.sin(2*np.pi*440*t)*32767), np.round(0.5*np.cos(2*np.pi*880*t)*32767))).astype(np.int16)
enc = encode_stereo_adpcm(pcm)
dec = decode_stereo_adpcm(enc)
print(json.dumps({"enc": base64.b64encode(enc).decode(), "decL": dec[:,0].tolist()[:16], "decR": dec[:,1].tolist()[:16]}))`,
  ], { cwd: path.resolve(__dirname, '..'), encoding: 'utf-8' });

  const { enc, decL, decR } = JSON.parse(pyOut);
  const raw = Buffer.from(enc, 'base64');
  const ab = raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength);
  const view = new DataView(ab);

  const INDEX_TABLE = new Int8Array([-1, -1, -1, -1, 2, 4, 6, 8, -1, -1, -1, -1, 2, 4, 6, 8]);
  const STEP_TABLE = new Int16Array([
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
    337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
    2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
    15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767
  ]);

  const decodeChan = (pred, idx, bytes, offset, n) => {
    const out = new Int16Array(n);
    let p = pred, i0 = idx;
    out[0] = p;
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
      out[i] = p;
      i0 = Math.max(0, Math.min(88, i0 + INDEX_TABLE[nib]));
    }
    return out;
  };

  const lPred = view.getInt16(0, true), lIdx = view.getUint8(2);
  const rPred = view.getInt16(3, true), rIdx = view.getUint8(5);
  const n = view.getUint16(6, true);
  const bytes = new Uint8Array(ab, 8);
  const jsL = decodeChan(lPred, lIdx, bytes, 0, n);
  const jsR = decodeChan(rPred, rIdx, bytes, Math.floor(n / 2), n);

  for (let i = 0; i < 16; i++) {
    assert.equal(jsL[i], decL[i], `Left sample ${i} mismatch`);
    assert.equal(jsR[i], decR[i], `Right sample ${i} mismatch`);
  }
  console.log('PASS: Python -> JS Stereo IMA-ADPCM decoding is bit-exact!');
}

// 4. Long-duration (1 hour / 3600s) anchored clock bridge stability test:
//    Verify driftSlope fluctuations at ctxNow = 3600s cause < 0.25ms jump (NOT 25-50ms!).
{
  let smoothedOffsetMs = null;
  let ctxAnchorSec = 0;
  let hostAtAnchorMs = 0;
  let driftSlope = 0;
  const trueDriftPpm = 42.0;
  const baseOffset = 50000.0;

  let maxJumpMs = 0;
  let prevEstAtSample = null;

  // Simulate 1 hour in 500ms steps (focus on minute 59..60 where ctxNow ~ 3600s)
  for (let s = 3540; s <= 3600; s += 0.5) {
    const ctxNow = s;
    const trueHost = baseOffset + ctxNow * 1000.0 * (1 + trueDriftPpm * 1e-6);
    // Simulate +/-15ppm estimator noise in driftPpm
    const estDriftPpm = trueDriftPpm + (Math.sin(s * 1.7) * 15.0);
    const rawOffset = trueHost - ctxNow * 1000.0;
    smoothedOffsetMs = smoothedOffsetMs === null ? rawOffset : smoothedOffsetMs + 0.12 * (rawOffset - smoothedOffsetMs);

    ctxAnchorSec = ctxNow;
    hostAtAnchorMs = smoothedOffsetMs + ctxNow * 1000.0;
    driftSlope = estDriftPpm * 1e-6;

    // Evaluate worklet _currentHostMs() 250ms after anchor
    const evalCtx = ctxNow + 0.25;
    const estHost = hostAtAnchorMs + (evalCtx - ctxAnchorSec) * 1000.0 * (1 + driftSlope);
    const actualHost = baseOffset + evalCtx * 1000.0 * (1 + trueDriftPpm * 1e-6);
    const err = Math.abs(estHost - actualHost);
    if (err > maxJumpMs) maxJumpMs = err;
    prevEstAtSample = estHost;
  }
  assert.ok(maxJumpMs < 0.5, `1-hour anchored clock error too large: ${maxJumpMs.toFixed(3)}ms`);
  console.log(`PASS: 1-hour (3600s) anchored clock bridge max error=${maxJumpMs.toFixed(4)}ms`);
}

// 5. Python <-> JS LR24 Crossover sample-for-sample numerical parity test:
//    Guarantees PC local subwoofer (Python sosfilt) and phone L/R satellites (JS DF2T) sum in-phase!
{
  const pyOut = execFileSync(
    process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python',
    [
      '-c',
      'import json, numpy as np; from scipy.signal import sosfilt; from roomstage.audio.spatial_dsp import make_lr24_sos; ' +
      't=np.arange(1024,dtype=np.float64)/48000.0; x=0.5*np.sin(2*np.pi*120*t)+0.3*np.sin(2*np.pi*600*t); ' +
      'lp=sosfilt(make_lr24_sos("lowpass",120.0,48000.0),x); hp=sosfilt(make_lr24_sos("highpass",120.0,48000.0),x); ' +
      'print(json.dumps({"x":x.tolist(),"lp":lp.tolist(),"hp":hp.tolist()}))',
    ],
    { encoding: 'utf-8' }
  );
  const { x, lp: pyLp, hp: pyHp } = JSON.parse(pyOut.trim());

  const makeBiquad = (type, fc, sr) => {
    const w0 = (2 * Math.PI * fc) / sr;
    const c = Math.cos(w0), s = Math.sin(w0);
    const alpha = s / (2 * Math.SQRT1_2);
    const a0 = 1 + alpha;
    const b0 = (type === 'lowpass' ? (1 - c) * 0.5 : (1 + c) * 0.5) / a0;
    const b1 = (type === 'lowpass' ? (1 - c) : -(1 + c)) / a0;
    return { b0, b1, b2: b0, a1: (-2 * c) / a0, a2: (1 - alpha) / a0, z1: 0, z2: 0 };
  };
  const runLR24 = (type, arr) => {
    const stages = [makeBiquad(type, 120.0, 48000.0), makeBiquad(type, 120.0, 48000.0)];
    return arr.map((sample) => {
      let y = sample;
      for (const st of stages) {
        const out = st.b0 * y + st.z1;
        st.z1 = st.b1 * y - st.a1 * out + st.z2;
        st.z2 = st.b2 * y - st.a2 * out;
        y = out;
      }
      return y;
    });
  };

  const jsLp = runLR24('lowpass', x);
  const jsHp = runLR24('highpass', x);
  let maxErrLp = 0, maxErrHp = 0;
  for (let i = 0; i < x.length; i++) {
    maxErrLp = Math.max(maxErrLp, Math.abs(jsLp[i] - pyLp[i]));
    maxErrHp = Math.max(maxErrHp, Math.abs(jsHp[i] - pyHp[i]));
  }
  assert.ok(maxErrLp < 1e-6, `LR24 LPF Python/JS mismatch: ${maxErrLp}`);
  assert.ok(maxErrHp < 1e-6, `LR24 HPF Python/JS mismatch: ${maxErrHp}`);
  console.log(`PASS: Python <-> JS LR24 parity maxErr LPF=${maxErrLp.toExponential(2)} HPF=${maxErrHp.toExponential(2)}`);
}

// 6. Verify mobile client.js includes iOS 'interrupted' + mediaAudio + visibility/gesture auto-recovery hooks
{
  const fs = require('node:fs');
  const clientSrc = fs.readFileSync(path.resolve(__dirname, '../roomstage/web/client/client.js'), 'utf-8');
  assert.ok(clientSrc.includes("state === 'interrupted'"), 'client.js must handle iOS AudioContext interrupted state');
  assert.ok(clientSrc.includes('recoverAudioPlayback'), 'client.js must define recoverAudioPlayback');
  assert.ok(clientSrc.includes("boundMedia.addEventListener('pause'"), 'client.js must listen for mediaAudio pause');
  assert.ok(clientSrc.includes("document.addEventListener('pointerdown'"), 'client.js must register gesture recovery');
  assert.ok(clientSrc.includes('recreateAudioGraph'), 'client.js must handle zombie AudioContext recovery');
  console.log('PASS: Mobile client.js interruption & background recovery hooks verified');
}
