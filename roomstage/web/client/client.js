'use strict';
(() => {
  const el = id => document.getElementById(id);
  const { RobustClockFilter } = window.RoomStageClock;

  const tokenKey = `RoomStageLite.token.${location.host}`;
  const clientIdKey = 'RoomStageLite.clientId';
  const bgKeepAliveKey = 'RoomStageLite.bgKeepAlive';

  try {
    const savedBg = localStorage.getItem(bgKeepAliveKey);
    if (el('bgKeepAlive')) {
      el('bgKeepAlive').checked = savedBg === null ? true : savedBg !== '0';
    }
  } catch {}

  let token = new URLSearchParams(location.hash.slice(1)).get('join') || '';
  if (!token) { try { token = localStorage.getItem(tokenKey) || ''; } catch {} }
  else { try { localStorage.setItem(tokenKey, token); } catch {} }

  let clientId = '';
  try {
    clientId = localStorage.getItem(clientIdKey) || '';
    if (!clientId) {
      clientId = 'phone_' + Array.from(crypto.getRandomValues(new Uint8Array(5))).map(b => b.toString(16).padStart(2, '0')).join('');
      localStorage.setItem(clientIdKey, clientId);
    }
  } catch {
    clientId = 'phone_' + Math.random().toString(16).slice(2, 10);
  }

  async function detectDeviceLabel() {
    const ua = navigator.userAgent;

    // 1. Android / Chromium HTTPS: try high-entropy Client Hints for exact hardware model
    if (navigator.userAgentData && navigator.userAgentData.getHighEntropyValues) {
      try {
        const hints = await navigator.userAgentData.getHighEntropyValues(['model', 'platform']);
        if (hints.model && hints.model.trim()) {
          return hints.model.trim();
        }
      } catch {}
    }

    // 2. iPhone: Apple freezes Safari UA version (e.g. OS 18_7) and hides exact model name;
    //    infer hardware generation cleanly from logical screen dimensions + devicePixelRatio.
    if (/iPhone/.test(ua)) {
      const w = Math.min(screen.width, screen.height);
      const h = Math.max(screen.width, screen.height);
      const dpr = Math.round(window.devicePixelRatio || 2);
      const key = `${w}x${h}@${dpr}x`;
      const iosMap = {
        '440x956@3x': 'iPhone 16/17 Pro Max',
        '402x874@3x': 'iPhone 16/17 Pro',
        '430x932@3x': 'iPhone 14/15/16 Plus·Max',
        '393x852@3x': 'iPhone 14 Pro / 15 / 16',
        '428x926@3x': 'iPhone 12/13/14 Plus·Max',
        '390x844@3x': 'iPhone 12 / 13 / 14',
        '375x812@3x': 'iPhone X/XS/11 Pro/mini',
        '414x896@3x': 'iPhone XS Max / 11 Pro Max',
        '414x896@2x': 'iPhone XR / 11',
        '414x736@3x': 'iPhone 6/7/8 Plus',
        '375x667@2x': 'iPhone SE / 8',
      };
      return iosMap[key] || `iPhone (${w}×${h})`;
    }

    if (/iPad/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)) {
      const w = Math.min(screen.width, screen.height);
      const h = Math.max(screen.width, screen.height);
      const ipadMap = {
        '1024x1366': 'iPad Pro 12.9/13"',
        '1032x1376': 'iPad Pro 13"',
        '834x1210': 'iPad Pro 11"',
        '834x1194': 'iPad Pro 11"',
        '820x1180': 'iPad Air / 10代',
        '744x1133': 'iPad mini',
        '768x1024': 'iPad',
      };
      return ipadMap[`${w}x${h}`] || `iPad (${w}×${h})`;
    }

    // 3. Android UA fallback model extraction: "; Pixel 8 Build/..." or "; 23116PN5BC Build/..."
    if (/Android/.test(ua)) {
      const m = ua.match(/Android[^;]*;\s*([^;)]+?)(?:\s+Build\/|\))/i);
      if (m && m[1] && !/^K$/i.test(m[1].trim())) {
        return m[1].trim();
      }
      return 'Android 手机';
    }

    if (/Macintosh/.test(ua)) return 'Mac 浏览器';
    return '局域网浏览器';
  }
  let deviceLabel = /iPhone/.test(navigator.userAgent) ? 'iPhone' : /iPad/.test(navigator.userAgent) ? 'iPad' : /Android/.test(navigator.userAgent) ? 'Android 手机' : '局域网浏览器';
  const deviceLabelReady = detectDeviceLabel().then((label) => {
    deviceLabel = label;
    if (el('deviceTag')) el('deviceTag').textContent = deviceLabel;
    recordLog('INFO', 'device-id', `clientId=${clientId} label="${deviceLabel}" screen=${screen.width}x${screen.height}@${window.devicePixelRatio || 1}x secure=${window.isSecureContext === true}`);
    return label;
  });

  const clock = new RobustClockFilter();
  const MAX_DEVICE_LOGS = 2500;
  const sessionStartPerf = performance.now();
  const sessionStartIso = new Date().toISOString();
  const deviceLogs = [];
  let droppedLogs = 0;
  let telemetryTick = 0;
  let lastLoggedUnderruns = 0;
  let lastLoggedResyncs = 0;
  let lastHighErrLogPerf = -1e9;
  let lastAutoResumeLogPerf = -1e9;

  let ws = null;
  let audioCtx = null;
  let workletNode = null;
  let fallbackPlayer = null;
  let gainNode = null;
  let mediaDest = null;
  let mediaAudio = null;
  let wakeLock = null;

  function fmtLocalWallTime(d = new Date()) {
    const p2 = n => String(n).padStart(2, '0');
    const p3 = n => String(n).padStart(3, '0');
    return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}.${p3(d.getMilliseconds())}`;
  }

  function updateLogCountBadge() {
    const node = el('logCountBadge');
    if (node) node.textContent = `${deviceLogs.length} 条`;
  }

  function setLogActionStatus(text, kind = '') {
    const node = el('logActionStatus');
    if (!node) return;
    node.textContent = text;
    node.className = 'log-status' + (kind ? ` ${kind}` : '');
    node.hidden = !text;
  }

  function recordLog(level, tag, detail = '') {
    const upSec = ((performance.now() - sessionStartPerf) / 1000).toFixed(1);
    const suffix = detail ? ` ${detail}` : '';
    const line = `[${fmtLocalWallTime()}] [+${upSec}s] ${level.padEnd(5, ' ')} ${tag}${suffix}`;
    if (deviceLogs.length >= MAX_DEVICE_LOGS) {
      deviceLogs.shift();
      droppedLogs++;
    }
    deviceLogs.push(line);
    updateLogCountBadge();
  }

  let playing = false;
  let connected = false;
  let kicked = false;
  let audioInterrupted = false;
  let recoveryInFlight = false;
  let lastRecoveryAttemptPerf = -1e9;
  let lastRecreatePerf = -1e9;
  let lastAudioPacketPerf = 0;
  let lastWorkletTelemetryPerf = 0;
  let lastCtxTimeSample = -1;
  let lastCtxTimeAdvancePerf = 0;
  let zombieKickCount = 0;
  let reconnectTimer = null;
  let pingTimer = null;
  let telemetryTimer = null;
  let clockPushTimer = null;
  let routeChangedFlag = false;
  let lastTelemetry = { liveErrorMs: 0, ratePpm: 0, bufferHeadroomMs: 0, underrunCount: 0, resyncCount: 0 };
  let syncParams = { commonTargetMs: 200, anchorOffsetMs: 0, manualTrimMs: 0 };
  let smoothedOffsetMs = null; // smoothed (hostNowMs - ctxNow * 1000.0), anchored at current ctxNow!
  let remoteVolume = 1.0;
  let remoteMuted = false;
  let masterVolume = 1.0;
  let masterMuted = false;
  let loudnessTrimDb = 0.0;
  let draggingMasterVol = false;
  let lastMasterVolSendPerf = 0;
  let mediaState = { available: false, title: '', artist: '', album: '', app: '', status: 'idle' };
  let spatialConfig = { mode: 'whole_home', role: 'FULL', hasSub: false, crossoverHz: 120, satelliteHpf: true };
  const errorHistory = [];
  const MAX_ERROR_HISTORY = 42;
  let isCalibrating = false;

  // Optional Phone Reference Microphone state
  let micStream = null;
  let micCtx = null;
  let micNode = null;

  const isSecure = window.isSecureContext === true;
  let hasWorklet = Boolean(isSecure && window.AudioWorkletNode);
  const hasMic = Boolean(isSecure && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);

  function updateModeBadge() {
    el('modeBadge').textContent = hasWorklet ? 'HTTPS · WORKLET' : 'HTTP · COMPAT';
    el('modeBadge').classList.toggle('secure', hasWorklet);
    if (el('deviceTag')) el('deviceTag').textContent = deviceLabel;
  }
  updateModeBadge();
  if (!isSecure) {
    el('httpsHint').hidden = false;
  }

  function updateSpatialBadge() {
    const node = el('spatialRoleBadge');
    if (!node) return;
    if (spatialConfig.mode !== 'multi_stereo' || spatialConfig.role === 'FULL') {
      node.textContent = '全屋立体声';
      node.className = 'role-badge';
      return;
    }
    const labels = {
      L: 'L · 左声道',
      R: 'R · 右声道',
      SUB: `SUB · 低音 ≤${Math.round(spatialConfig.crossoverHz)}Hz`,
      C: 'C · 中置人声',
      SL: 'SL · 左环绕',
      SR: 'SR · 右环绕',
    };
    node.textContent = labels[spatialConfig.role] || spatialConfig.role;
    node.className = spatialConfig.role === 'SUB' ? 'role-badge sub' : 'role-badge spatial';
  }
  updateSpatialBadge();

  function applySpatialConfig(cfg) {
    if (cfg && typeof cfg === 'object') {
      spatialConfig = {
        mode: cfg.mode === 'multi_stereo' ? 'multi_stereo' : 'whole_home',
        role: typeof cfg.role === 'string' ? cfg.role : 'FULL',
        hasSub: Boolean(cfg.hasSub),
        crossoverHz: Number.isFinite(cfg.crossoverHz) ? cfg.crossoverHz : 120,
        satelliteHpf: typeof cfg.satelliteHpf === 'boolean' ? cfg.satelliteHpf : true,
      };
    }
    updateSpatialBadge();
    if (workletNode) {
      workletNode.port.postMessage({ type: 'spatial-config', ...spatialConfig });
    }
    if (fallbackPlayer) {
      fallbackPlayer.setSpatialConfig(spatialConfig);
    }
  }

  function updateHostGainBadge() {
    const node = el('hostGainBadge');
    if (!node) return;
    if (isCalibrating) node.textContent = '声学校准 100%';
    else if (remoteMuted || masterMuted) node.textContent = masterMuted ? '全局已静音' : '本机已静音';
    else node.textContent = `有效增益 ${Math.round(remoteVolume * masterVolume * 100)}%`;
  }
  updateHostGainBadge();

  function setStatus(title, desc, live = false) {
    el('statusTitle').textContent = title;
    el('statusDesc').textContent = desc;
    el('statusDot').classList.toggle('live', live);
  }

  function sendJson(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(obj));
    }
  }

  function applyOutputGain() {
    updateHostGainBadge();
    if (!gainNode || !audioCtx) return;
    // Always output full gain during acoustic calibration so muted/quiet sliders never break measurement
    const trimLin = Math.pow(10, Math.max(-12, Math.min(6, loudnessTrimDb)) / 20);
    const target = isCalibrating
      ? 1.0
      : ((remoteMuted || masterMuted) ? 0.0 : Math.max(0.0, Math.min(2.5, remoteVolume * masterVolume * trimLin)));
    try {
      gainNode.gain.setTargetAtTime(target, audioCtx.currentTime, 0.015);
    } catch {
      gainNode.gain.value = target;
    }
  }

  function pushClockToWorklet(forceReset = false) {
    if (!workletNode || !audioCtx || !clock.ready) return;
    // Anchor host time AT THE CURRENT ctxNow (NOT ctxTime = 0!) so driftSlope updates
    // after 30+ minutes of playback NEVER teleport the playout clock!
    const perfNow = performance.now();
    const ctxNow = audioCtx.currentTime;
    const hostNowMs = clock.clientToHostMs(perfNow);
    const driftSlope = clock.driftPpm * 1e-6;
    const rawOffsetMs = hostNowMs - ctxNow * 1000.0;
    if (forceReset || smoothedOffsetMs === null || Math.abs(rawOffsetMs - smoothedOffsetMs) > 40.0) {
      if (!forceReset && smoothedOffsetMs !== null && Math.abs(rawOffsetMs - smoothedOffsetMs) > 40.0) {
        recordLog(
          'WARN',
          'clock-jump',
          `delta=${(rawOffsetMs - smoothedOffsetMs).toFixed(2)}ms rawOff=${rawOffsetMs.toFixed(1)}ms prevOff=${smoothedOffsetMs.toFixed(1)}ms ctxNow=${ctxNow.toFixed(2)}s drift=${clock.driftPpm.toFixed(1)}ppm rtt=${clock.minRttMs.toFixed(1)}ms`
        );
      }
      smoothedOffsetMs = rawOffsetMs;
    } else {
      smoothedOffsetMs = smoothedOffsetMs + 0.12 * (rawOffsetMs - smoothedOffsetMs);
    }
    workletNode.port.postMessage({
      type: 'clock',
      ready: true,
      ctxAnchorSec: ctxNow,
      hostAtAnchorMs: smoothedOffsetMs + ctxNow * 1000.0,
      driftSlope,
    });
  }

  function onProbeStarted(info) {
    if (!info) return;
    const nowHost = Number.isFinite(info.workletHostMs)
      ? info.workletHostMs
      : (clock.ready ? clock.clientToHostMs(performance.now()) : null);
    if (nowHost !== null && Number.isFinite(info.emitHostMs)) {
      const elapsedHostMs = nowHost - info.emitHostMs;
      sendJson({ type: 'probe-played', burstId: info.burstId, elapsedHostMs });
    }
  }

  function isAudioCtxInactive(ctx = audioCtx) {
    return Boolean(ctx && (ctx.state === 'suspended' || ctx.state === 'interrupted'));
  }

  async function requestWakeLockIfNeeded() {
    if (!playing || !navigator.wakeLock || document.visibilityState !== 'visible' || wakeLock) return;
    try {
      wakeLock = await navigator.wakeLock.request('screen');
      recordLog('INFO', 'wake-lock', 'acquired');
      wakeLock.addEventListener('release', () => {
        wakeLock = null;
        recordLog('INFO', 'wake-lock', 'released');
      });
    } catch (err) {
      recordLog('WARN', 'wake-lock', `failed="${err && err.message ? err.message : String(err)}"`);
    }
  }

  function resetPlayoutAfterResume(reason) {
    smoothedOffsetMs = null;
    if (workletNode) workletNode.port.postMessage({ type: 'reset' });
    if (fallbackPlayer) fallbackPlayer.reset();
    pushClockToWorklet(true);
    applyOutputGain();
    if ('mediaSession' in navigator) {
      try { navigator.mediaSession.playbackState = 'playing'; } catch {}
    }
    sendJson({ type: 'play-state', playing: true, audioState: audioCtx ? audioCtx.state : 'running' });
    recordLog(
      'INFO',
      'audio-recovered',
      `reason=${reason} state=${audioCtx ? audioCtx.state : 'none'} mediaPaused=${mediaAudio ? mediaAudio.paused : 'na'} ctxTime=${audioCtx ? audioCtx.currentTime.toFixed(2) : '-'}s`
    );
    if (connected) {
      setStatus('正在同步收听', '主机开始播放或声学对齐后将自动同步出声', true);
    }
  }

  async function recreateAudioGraph(reason) {
    const nowPerf = performance.now();
    if (nowPerf - lastRecreatePerf < 15000) return false;
    lastRecreatePerf = nowPerf;
    recordLog('WARN', 'audio-recreate', `reason=${reason}`);
    const oldCtx = audioCtx;
    const oldMedia = mediaAudio;
    audioCtx = null;
    workletNode = null;
    fallbackPlayer = null;
    gainNode = null;
    mediaDest = null;
    mediaAudio = null;
    smoothedOffsetMs = null;
    try {
      if (oldMedia) {
        oldMedia.pause();
        oldMedia.srcObject = null;
      }
    } catch {}
    try {
      if (oldCtx && oldCtx.state !== 'closed') {
        await oldCtx.close().catch(() => {});
      }
    } catch {}
    if (!playing) return false;
    try {
      await initAudioGraph();
      if (isAudioCtxInactive(audioCtx)) await audioCtx.resume().catch(() => {});
      if (mediaAudio && mediaAudio.paused) await mediaAudio.play().catch(() => {});
      const ok = Boolean(audioCtx && audioCtx.state === 'running' && (!mediaAudio || !mediaAudio.paused));
      if (ok) {
        audioInterrupted = false;
        zombieKickCount = 0;
        lastCtxTimeSample = audioCtx.currentTime;
        lastCtxTimeAdvancePerf = performance.now();
        resetPlayoutAfterResume(`recreate:${reason}`);
        requestWakeLockIfNeeded();
      }
      return ok;
    } catch (err) {
      recordLog('WARN', 'audio-recreate-err', `err="${err && err.message ? err.message : String(err)}"`);
      return false;
    }
  }

  async function recoverAudioPlayback(reason, opts = {}) {
    const fromGesture = Boolean(opts.fromGesture);
    const forceKickMedia = Boolean(opts.forceKickMedia);
    if (!playing || !audioCtx || recoveryInFlight) return false;

    const nowPerf = performance.now();
    if (!fromGesture && !forceKickMedia && (nowPerf - lastRecoveryAttemptPerf) < 1200) {
      return false;
    }

    const ctxInactive = audioCtx.state !== 'running';
    const mediaPaused = Boolean(mediaAudio && mediaAudio.paused);
    if (!ctxInactive && !mediaPaused && !audioInterrupted && !forceKickMedia) {
      return true;
    }

    recoveryInFlight = true;
    lastRecoveryAttemptPerf = nowPerf;
    try {
      if (audioCtx.state === 'closed') {
        return await recreateAudioGraph(`closed:${reason}`);
      }
      if (nowPerf - lastAutoResumeLogPerf > 2500 || fromGesture || forceKickMedia) {
        lastAutoResumeLogPerf = nowPerf;
        recordLog(
          'WARN',
          'audio-recover-try',
          `reason=${reason} state=${audioCtx.state} mediaPaused=${mediaAudio ? mediaAudio.paused : 'na'} interrupted=${audioInterrupted} gesture=${fromGesture} kick=${forceKickMedia}`
        );
      }

      if (audioCtx.state !== 'running') {
        await audioCtx.resume().catch(() => {});
      } else if (forceKickMedia) {
        // Brief suspend -> resume cycle helps kick stalled CoreAudio render units on iOS WebKit
        await audioCtx.suspend().catch(() => {});
        await audioCtx.resume().catch(() => {});
      }

      if (mediaAudio) {
        if (forceKickMedia && mediaDest) {
          try {
            mediaAudio.pause();
            mediaAudio.srcObject = null;
            mediaAudio.srcObject = mediaDest.stream;
          } catch {}
        }
        if (mediaAudio.paused || forceKickMedia) {
          await mediaAudio.play().catch(() => {});
        }
      }

      const recovered = Boolean(audioCtx && audioCtx.state === 'running' && (!mediaAudio || !mediaAudio.paused));
      if (recovered) {
        const shouldReset = audioInterrupted || ctxInactive || mediaPaused || forceKickMedia;
        audioInterrupted = false;
        zombieKickCount = 0;
        lastCtxTimeSample = audioCtx.currentTime;
        lastCtxTimeAdvancePerf = performance.now();
        if (shouldReset) {
          resetPlayoutAfterResume(reason);
        }
        requestWakeLockIfNeeded();
        return true;
      }

      audioInterrupted = true;
      if (document.visibilityState === 'visible' && connected) {
        setStatus('音频已中断 · 轻点屏幕任意处续播', '系统语音或通话中断了播放，正尝试自动恢复，也可轻点页面任意处立即续播', false);
      }
      return false;
    } finally {
      recoveryInFlight = false;
    }
  }

  async function initAudioGraph() {
    if (audioCtx) {
      if (isAudioCtxInactive(audioCtx)) await audioCtx.resume();
      return;
    }
    const AC = window.AudioContext || window.webkitAudioContext;
    try {
      audioCtx = new AC({ sampleRate: 48000, latencyHint: 'interactive' });
    } catch {
      audioCtx = new AC();
    }
    const boundCtx = audioCtx;
    boundCtx.addEventListener('statechange', () => {
      if (boundCtx !== audioCtx) return;
      const st = boundCtx.state;
      recordLog('INFO', 'audio-state', `state=${st} ctxTime=${boundCtx.currentTime.toFixed(2)}s mediaPaused=${mediaAudio ? mediaAudio.paused : 'na'} playing=${playing}`);
      if (!playing) return;
      if (st === 'interrupted' || st === 'suspended') {
        audioInterrupted = true;
        sendJson({ type: 'play-state', playing: true, audioState: st });
        if (connected) {
          setStatus('音频被系统中断', '语音或通话结束后将自动恢复收听（若未恢复轻点页面即可）', false);
        }
        setTimeout(() => recoverAudioPlayback(`statechange-${st}`), 900);
      } else if (st === 'running') {
        if (audioInterrupted || (mediaAudio && mediaAudio.paused)) {
          recoverAudioPlayback('statechange-running');
        }
      }
    });
    gainNode = audioCtx.createGain();
    applyOutputGain();

    const useBg = el('bgKeepAlive').checked;
    if (useBg && audioCtx.createMediaStreamDestination) {
      mediaDest = audioCtx.createMediaStreamDestination();
      gainNode.connect(mediaDest);
      mediaAudio = new Audio();
      mediaAudio.setAttribute('playsinline', '');
      mediaAudio.srcObject = mediaDest.stream;
      mediaAudio.volume = 1.0;
      const boundMedia = mediaAudio;
      boundMedia.addEventListener('pause', () => {
        if (boundMedia !== mediaAudio || !playing) return;
        audioInterrupted = true;
        recordLog('WARN', 'media-pause', `ctxState=${audioCtx ? audioCtx.state : 'none'} vis=${document.visibilityState}`);
        if (connected) {
          setStatus('音频被系统暂停', '语音或通话结束后将自动恢复收听（若未恢复轻点页面即可）', false);
        }
        setTimeout(() => recoverAudioPlayback('media-pause-retry'), 800);
      });
      boundMedia.addEventListener('playing', () => {
        if (boundMedia !== mediaAudio || !playing) return;
        if (audioInterrupted) {
          audioInterrupted = false;
          zombieKickCount = 0;
          lastCtxTimeSample = audioCtx ? audioCtx.currentTime : -1;
          lastCtxTimeAdvancePerf = performance.now();
          resetPlayoutAfterResume('media-playing');
        }
      });
      boundMedia.addEventListener('stalled', () => {
        if (boundMedia !== mediaAudio || !playing) return;
        recordLog('WARN', 'media-stalled', `ctxState=${audioCtx ? audioCtx.state : 'none'}`);
        recoverAudioPlayback('media-stalled');
      });
      boundMedia.addEventListener('ended', () => {
        if (boundMedia !== mediaAudio || !playing) return;
        audioInterrupted = true;
        recordLog('WARN', 'media-ended', `ctxState=${audioCtx ? audioCtx.state : 'none'}`);
        recoverAudioPlayback('media-ended', { forceKickMedia: true });
      });
      await mediaAudio.play().catch(() => {});
    } else {
      gainNode.connect(audioCtx.destination);
    }

    let workletLoaded = false;
    if (hasWorklet && audioCtx.audioWorklet) {
      try {
        await audioCtx.audioWorklet.addModule('/client/audio-worklet.js');
        workletNode = new AudioWorkletNode(audioCtx, 'roomstage-playout', {
          numberOfInputs: 0,
          numberOfOutputs: 1,
          outputChannelCount: [2],
        });
        workletNode.connect(gainNode);
        workletNode.port.onmessage = (e) => {
          const d = e.data;
          if (!d) return;
          if (d.type === 'telemetry') {
            lastWorkletTelemetryPerf = performance.now();
            lastTelemetry = d;
            renderTelemetry();
          } else if (d.type === 'probe-started') {
            onProbeStarted(d);
          }
        };
        workletNode.port.postMessage({ type: 'sync-params', ...syncParams, calibrating: isCalibrating });
        workletNode.port.postMessage({ type: 'spatial-config', ...spatialConfig });
        pushClockToWorklet(true);
        workletLoaded = true;
      } catch (err) {
        console.warn('AudioWorklet init failed, switching to fallback scheduler:', err);
        recordLog('WARN', 'worklet-fallback', `err="${err && err.message ? err.message : String(err)}"`);
        hasWorklet = false;
        updateModeBadge();
        sendJson({ type: 'capabilities', hasWorklet: false, micCapable: hasMic, secureContext: isSecure });
      }
    }

    if (!workletLoaded) {
      fallbackPlayer = new window.RoomStageFallbackPlayer(audioCtx, gainNode, clock, onProbeStarted);
      fallbackPlayer.setSyncParams(syncParams);
      fallbackPlayer.setSpatialConfig(spatialConfig);
    }

    recordLog(
      'INFO',
      'audio-init',
      `mode=${workletLoaded ? 'worklet' : 'fallback'} sr=${audioCtx.sampleRate} baseLat=${Number.isFinite(audioCtx.baseLatency) ? (audioCtx.baseLatency * 1000).toFixed(1) : '-'}ms outLat=${Number.isFinite(audioCtx.outputLatency) ? (audioCtx.outputLatency * 1000).toFixed(1) : '-'}ms bgRoute=${useBg} state=${audioCtx.state}`
    );

    if ('mediaSession' in navigator) {
      try {
        navigator.mediaSession.metadata = new MediaMetadata({
          title: 'RoomStage Lite 声同步音频',
          artist: '局域网多设备声学对齐播放',
        });
        navigator.mediaSession.playbackState = 'playing';
        navigator.mediaSession.setActionHandler('play', () => startListening());
        navigator.mediaSession.setActionHandler('pause', () => stopListening());
      } catch {}
    }

    await requestWakeLockIfNeeded();
  }

  async function startListening() {
    try {
      audioInterrupted = false;
      zombieKickCount = 0;
      await initAudioGraph();
      if (isAudioCtxInactive(audioCtx)) await audioCtx.resume();
      if (mediaAudio && mediaAudio.paused) await mediaAudio.play().catch(() => {});
      applyOutputGain();
      smoothedOffsetMs = null;
      if (workletNode) workletNode.port.postMessage({ type: 'reset' });
      if (fallbackPlayer) fallbackPlayer.reset();
      pushClockToWorklet(true);
      playing = true;
      lastCtxTimeSample = audioCtx ? audioCtx.currentTime : -1;
      lastCtxTimeAdvancePerf = performance.now();
      lastWorkletTelemetryPerf = performance.now();
      if ('mediaSession' in navigator) {
        try { navigator.mediaSession.playbackState = 'playing'; } catch {}
      }
      await requestWakeLockIfNeeded();
      el('listenBtn').textContent = '暂停收听';
      el('listenBtn').classList.add('active');
      sendJson({ type: 'play-state', playing: true, audioState: audioCtx?.state || 'running' });
      recordLog('INFO', 'play-start', `audioState=${audioCtx?.state || 'unknown'} mediaPaused=${mediaAudio ? mediaAudio.paused : 'na'} ctxTime=${audioCtx ? audioCtx.currentTime.toFixed(2) : '-'}s`);
      setStatus('正在同步收听', '主机开始播放或声学对齐后将自动同步出声', true);
    } catch (err) {
      recordLog('WARN', 'play-error', `err="${err && err.message ? err.message : String(err)}"`);
      setStatus('音频启动受阻', `请再次点击「开始收听」授权浏览器播放 (${err.message})`);
    }
  }

  function stopListening() {
    playing = false;
    audioInterrupted = false;
    zombieKickCount = 0;
    el('listenBtn').textContent = '开始收听';
    el('listenBtn').classList.remove('active');
    if (workletNode) workletNode.port.postMessage({ type: 'reset' });
    if (fallbackPlayer) fallbackPlayer.reset();
    if (audioCtx && audioCtx.state === 'running') audioCtx.suspend().catch(() => {});
    if (mediaAudio) mediaAudio.pause();
    if ('mediaSession' in navigator) {
      try { navigator.mediaSession.playbackState = 'paused'; } catch {}
    }
    if (wakeLock) { wakeLock.release().catch(() => {}); wakeLock = null; }
    sendJson({ type: 'play-state', playing: false, audioState: audioCtx?.state || 'suspended' });
    recordLog('INFO', 'play-stop', `audioState=${audioCtx?.state || 'idle'}`);
    if (connected) setStatus('已连接（已暂停）', '点击「开始收听」恢复多设备同步播放', false);
  }

  async function setPhoneMic(enable) {
    if (!enable) {
      if (micNode) { micNode.disconnect(); micNode = null; }
      if (micStream) { micStream.getTracks().forEach(t => t.stop()); micStream = null; }
      if (micCtx) { await micCtx.close().catch(() => {}); micCtx = null; }
      el('micBanner').hidden = true;
      sendJson({ type: 'mic-status', active: false });
      return;
    }
    if (!hasMic) {
      sendJson({ type: 'mic-status', active: false, error: '需要 HTTPS 才能访问手机麦克风' });
      return;
    }
    try {
      micStream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 },
      });
      const AC = window.AudioContext || window.webkitAudioContext;
      micCtx = new AC({ sampleRate: 48000 });
      await micCtx.audioWorklet.addModule('/client/phone-mic-worklet.js');
      const src = micCtx.createMediaStreamSource(micStream);
      micNode = new AudioWorkletNode(micCtx, 'roomstage-mic');
      src.connect(micNode);
      micNode.port.onmessage = (e) => {
        if (!ws || ws.readyState !== WebSocket.OPEN) return;
        const { pcm, sampleRate } = e.data;
        const estHostEnd = clock.ready ? clock.clientToHostMs(performance.now()) : 0;
        const pkt = new ArrayBuffer(14 + pcm.byteLength);
        const dv = new DataView(pkt);
        dv.setUint16(0, 0x534D, true);
        dv.setUint32(2, sampleRate, true);
        dv.setFloat64(6, estHostEnd, true);
        new Uint8Array(pkt, 14).set(new Uint8Array(pcm));
        ws.send(pkt);
      };
      el('micBanner').hidden = false;
      sendJson({ type: 'mic-status', active: true });
      recordLog('INFO', 'mic-start', 'phone reference mic active');
    } catch (err) {
      recordLog('WARN', 'mic-error', `err="${err && err.message ? err.message : String(err)}"`);
      sendJson({ type: 'mic-status', active: false, error: err.message });
    }
  }

  function renderErrorSparkline(liveErrorMs) {
    const svg = el('errorSparkline');
    const inline = el('metricErrorInline');
    const err = Number.isFinite(liveErrorMs) ? liveErrorMs : 0;
    if (inline) {
      inline.textContent = `${err >= 0 ? '+' : ''}${err.toFixed(1)} ms`;
      inline.classList.remove('warn', 'bad');
      if (Math.abs(err) > 12) inline.classList.add('bad');
      else if (Math.abs(err) > 3) inline.classList.add('warn');
    }
    if (!svg) return;
    const w = 320;
    const h = 56;
    const mid = h / 2;
    const scale = (h * 0.44) / 25.0; // ±25ms full-scale
    const bandHalf = 2.5 * scale;
    const pts = errorHistory.length ? errorHistory : [0, 0];
    const n = Math.max(2, pts.length);
    const stroke = Math.abs(err) > 12 ? '#e1261c' : (Math.abs(err) > 3 ? '#b45309' : '#15803d');
    const coords = pts.map((v, idx) => {
      const x = (idx / (n - 1)) * (w - 8) + 4;
      const clamped = Math.max(-25, Math.min(25, v));
      const y = mid - clamped * scale;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(' ');

    svg.innerHTML =
      `<rect x="0" y="${(mid - bandHalf).toFixed(1)}" width="${w}" height="${(bandHalf * 2).toFixed(1)}" fill="#e8f5ec"/>` +
      `<line x1="0" y1="${mid}" x2="${w}" y2="${mid}" stroke="#b8b5ad" stroke-width="1" stroke-dasharray="3 3"/>` +
      `<polyline fill="none" stroke="${stroke}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" points="${coords}"/>`;
  }

  function renderMediaAndMasterVolume() {
    const disabled = !connected;
    el('mediaPrevBtn').disabled = disabled;
    el('mediaPlayPauseBtn').disabled = disabled;
    el('mediaNextBtn').disabled = disabled;
    el('masterMuteBtn').disabled = disabled;
    el('masterVolSlider').disabled = disabled;

    const appBadge = el('mediaAppBadge');
    const isMediaPlaying = mediaState.status === 'playing';
    const statusMap = { playing: '播放中', paused: '已暂停', stopped: '已停止', idle: '待机', closed: '待机', opened: '就绪', changing: '切歌中' };
    const stText = statusMap[mediaState.status] || '待机';
    appBadge.textContent = mediaState.app ? mediaState.app : stText;
    appBadge.classList.toggle('playing', isMediaPlaying);

    el('mediaTitle').textContent = mediaState.title || (mediaState.app ? `${mediaState.app} · ${stText}` : '等待主机播放媒体');
    const subParts = [];
    if (mediaState.artist) subParts.push(mediaState.artist);
    if (mediaState.album && mediaState.album !== mediaState.title) subParts.push(mediaState.album);
    if (mediaState.available) subParts.push(stText);
    el('mediaArtist').textContent = subParts.length ? subParts.join(' · ') : '支持控制电脑正在播放的音乐与视频';

    const playBtn = el('mediaPlayPauseBtn');
    const playSvg = '<svg class="m-ico" viewBox="0 0 12 12" aria-hidden="true"><polygon points="2.5,1.8 10.5,6 2.5,10.2" fill="currentColor"/></svg>';
    const pauseSvg = '<svg class="m-ico" viewBox="0 0 12 12" aria-hidden="true"><rect x="2.2" y="2" width="2.6" height="8" fill="currentColor"/><rect x="7.2" y="2" width="2.6" height="8" fill="currentColor"/></svg>';
    if (isMediaPlaying) {
      playBtn.innerHTML = `${pauseSvg}<span>暂停</span>`;
      playBtn.classList.add('solid');
    } else if (mediaState.status === 'paused') {
      playBtn.innerHTML = `${playSvg}<span>继续播放</span>`;
      playBtn.classList.remove('solid');
    } else {
      playBtn.innerHTML = `${playSvg}<span>播放 / 暂停</span>`;
      playBtn.classList.add('solid');
    }

    const pct = Math.round(masterVolume * 100);
    if (!draggingMasterVol) {
      el('masterVolSlider').value = String(pct);
    }
    el('masterVolVal').textContent = masterMuted ? 'MUTE' : `${pct}%`;
    const muteBtn = el('masterMuteBtn');
    muteBtn.textContent = masterMuted ? '已静音' : '全局音量';
    muteBtn.classList.toggle('muted', masterMuted);
  }

  function renderTelemetry() {
    const t = fallbackPlayer ? fallbackPlayer.getTelemetry() : lastTelemetry;
    el('metricTarget').textContent = `${Math.round(syncParams.commonTargetMs)} ms`;
    el('metricAnchor').textContent = `${syncParams.anchorOffsetMs >= 0 ? '+' : ''}${syncParams.anchorOffsetMs.toFixed(1)} ms`;
    renderErrorSparkline(t.liveErrorMs);
  }
  renderErrorSparkline(0);
  renderMediaAndMasterVolume();

  async function buildSingleDeviceLogReport() {
    const t = fallbackPlayer ? fallbackPlayer.getTelemetry() : lastTelemetry;
    const now = new Date();
    const header = [
      '========================================================================',
      'ROOMSTAGE LITE SINGLE-DEVICE DIAGNOSTIC LOG',
      '========================================================================',
      `Export Time      : ${fmtLocalWallTime(now)} (${now.toISOString()})`,
      `Session Start    : ${sessionStartIso}`,
      `Uptime           : ${((performance.now() - sessionStartPerf) / 1000).toFixed(1)} s`,
      `Device ID        : ${clientId}`,
      `Device Name      : ${deviceLabel}`,
      `Host Origin      : ${location.origin}`,
      `Secure Context   : ${isSecure}`,
      `Playout Engine   : ${hasWorklet ? 'AudioWorklet' : 'FallbackScheduledPlayer'}`,
      `BG KeepAlive     : ${el('bgKeepAlive').checked}`,
      `Screen           : ${screen.width}x${screen.height} @${window.devicePixelRatio || 1}x`,
      `User-Agent       : ${navigator.userAgent}`,
      `AudioContext     : ${audioCtx ? `state=${audioCtx.state} sr=${audioCtx.sampleRate} ctxTime=${audioCtx.currentTime.toFixed(2)}s baseLat=${Number.isFinite(audioCtx.baseLatency) ? (audioCtx.baseLatency * 1000).toFixed(1) : '-'}ms outLat=${Number.isFinite(audioCtx.outputLatency) ? (audioCtx.outputLatency * 1000).toFixed(1) : '-'}ms` : 'not-initialized'}`,
      `Connection       : connected=${connected} playing=${playing} calibrating=${isCalibrating}`,
      `Sync Params      : target=${syncParams.commonTargetMs.toFixed(1)}ms anchor=${syncParams.anchorOffsetMs.toFixed(2)}ms trim=${syncParams.manualTrimMs.toFixed(1)}ms`,
      `Clock Filter     : ready=${clock.ready} minRtt=${clock.ready ? clock.minRttMs.toFixed(2) : '-'}ms jitter=${clock.jitterMs.toFixed(2)}ms drift=${clock.driftPpm.toFixed(2)}ppm`,
      `Last Telemetry   : err=${t.liveErrorMs.toFixed(2)}ms rate=${t.ratePpm.toFixed(1)}ppm buf=${t.bufferHeadroomMs.toFixed(0)}ms underruns=${t.underrunCount} resyncs=${t.resyncCount}`,
      `Client Entries   : ${deviceLogs.length} (dropped=${droppedLogs})`,
      '',
      '--- [1] CLIENT DEVICE EVENTS & TELEMETRY ---',
      ...(deviceLogs.length ? deviceLogs : ['(暂无本地事件记录)']),
      '',
    ];

    let hostLines = null;
    if (token && clientId) {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 1800);
      try {
        const qs = new URLSearchParams({ token, client_id: clientId, lines: '400' });
        const resp = await fetch(`/api/client/device-telemetry?${qs.toString()}`, { signal: ctrl.signal });
        if (resp.ok) {
          const data = await resp.json();
          if (data && Array.isArray(data.lines)) hostLines = data.lines;
        }
      } catch {
        // Offline or unreachable host: gracefully export pure client-side log
      } finally {
        clearTimeout(timer);
      }
    }

    header.push('--- [2] HOST-SIDE TELEMETRY (THIS DEVICE ONLY) ---');
    if (hostLines === null) {
      header.push('(未连接到主机或主机未响应，仅包含本机采集的客户端日志)');
    } else if (hostLines.length === 0) {
      header.push('(主机侧暂无该设备的广播遥测记录)');
    } else {
      header.push(...hostLines);
    }
    header.push('');
    return header.join('\n');
  }

  function makeDeviceLogFilename() {
    const now = new Date();
    const p2 = n => String(n).padStart(2, '0');
    const stamp = `${now.getFullYear()}${p2(now.getMonth() + 1)}${p2(now.getDate())}-${p2(now.getHours())}${p2(now.getMinutes())}${p2(now.getSeconds())}`;
    const safeLabel = (deviceLabel || 'phone').replace(/[^A-Za-z0-9\u4e00-\u9fff_-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 24) || 'phone';
    const safeId = (clientId || 'device').replace(/[^A-Za-z0-9_-]+/g, '_').slice(0, 24);
    return `roomstage-${safeLabel}-${safeId}-${stamp}.log`;
  }

  async function exportDeviceLog() {
    const btn = el('exportLogBtn');
    btn.disabled = true;
    try {
      setLogActionStatus('正在整理本机诊断日志…');
      const text = await buildSingleDeviceLogReport();
      const filename = makeDeviceLogFilename();
      const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      a.rel = 'noopener';
      document.body.appendChild(a);
      a.click();
      a.remove();
      // Keep object URL alive briefly so iOS Safari finishes triggering the download
      setTimeout(() => URL.revokeObjectURL(url), 15000);
      setLogActionStatus(`已导出本机日志（${deviceLogs.length} 条）：${filename}`, 'ok');
      recordLog('INFO', 'log-export', `file=${filename} bytes=${blob.size}`);
    } catch (err) {
      setLogActionStatus(`导出失败：${err && err.message ? err.message : String(err)}`, 'err');
    } finally {
      btn.disabled = false;
    }
  }

  async function uploadDeviceLogToHost() {
    const btn = el('uploadLogBtn');
    if (!token) {
      setLogActionStatus('缺少加入密钥，无法上传到电脑，请使用左侧「导出本机日志」。', 'err');
      return;
    }
    btn.disabled = true;
    try {
      setLogActionStatus('正在上传本机日志到电脑日志目录…');
      const content = await buildSingleDeviceLogReport();
      const resp = await fetch('/api/client/upload-log', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          token,
          client_id: clientId,
          device_name: deviceLabel,
          content,
        }),
      });
      if (!resp.ok) {
        const msg = await resp.text().catch(() => '');
        throw new Error(`HTTP ${resp.status} ${msg}`.trim());
      }
      const res = await resp.json();
      setLogActionStatus(`已保存到电脑日志目录：${res.filename}`, 'ok');
      recordLog('INFO', 'log-upload', `saved=${res.filename}`);
    } catch (err) {
      setLogActionStatus(`上传失败（请检查局域网连接，也可点左侧直接导出）：${err && err.message ? err.message : String(err)}`, 'err');
    } finally {
      btn.disabled = false;
    }
  }

  function connect() {
    if (kicked) return;
    clearTimeout(reconnectTimer);
    clearInterval(pingTimer);
    clearInterval(telemetryTimer);
    clearInterval(clockPushTimer);

    if (!token) {
      setStatus('缺少加入密钥', '请直接扫描桌面端 RoomStage Lite 二维码打开本页面');
      el('listenBtn').disabled = true;
      recordLog('WARN', 'ws-abort', 'missing join token');
      return;
    }

    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${proto}//${location.host}/ws/client`;
    recordLog('INFO', 'ws-connect', wsUrl);
    ws = new WebSocket(wsUrl);
    ws.binaryType = 'arraybuffer';

    ws.onopen = async () => {
      await deviceLabelReady;
      recordLog('INFO', 'ws-open', `name="${deviceLabel}" hasWorklet=${hasWorklet} hasMic=${hasMic}`);
      sendJson({
        type: 'hello',
        token,
        clientId,
        name: deviceLabel,
        micCapable: hasMic,
        hasWorklet,
        secureContext: isSecure,
      });
    };

    ws.onerror = () => {
      recordLog('WARN', 'ws-error', 'websocket error event');
    };

    ws.onmessage = async (event) => {
      if (event.data instanceof ArrayBuffer) {
        if (!playing) return;
        lastAudioPacketPerf = performance.now();
        if (audioCtx && (audioCtx.state !== 'running' || (mediaAudio && mediaAudio.paused) || audioInterrupted)) {
          recoverAudioPlayback('packet-arrive');
        }
        if (workletNode) {
          workletNode.port.postMessage({ type: 'packet', buffer: event.data }, [event.data]);
        } else if (fallbackPlayer) {
          fallbackPlayer.ingestPacket(event.data);
        }
        return;
      }

      const msg = JSON.parse(event.data);
      switch (msg.type) {
        case 'welcome':
          connected = true;
          clientId = msg.clientId || clientId;
          syncParams = {
            commonTargetMs: msg.commonTargetMs ?? 200,
            anchorOffsetMs: msg.anchorOffsetMs ?? 0,
            manualTrimMs: msg.manualTrimMs ?? 0,
          };
          if (Number.isFinite(msg.masterVolume)) masterVolume = msg.masterVolume;
          if (typeof msg.masterMuted === 'boolean') masterMuted = msg.masterMuted;
          if (Number.isFinite(msg.loudnessDb)) loudnessTrimDb = msg.loudnessDb;
          if (msg.mediaState && typeof msg.mediaState === 'object') {
            mediaState = { ...mediaState, ...msg.mediaState };
          }
          if (msg.spatial && typeof msg.spatial === 'object') {
            applySpatialConfig(msg.spatial);
          }
          applyOutputGain();
          renderMediaAndMasterVolume();
          el('listenBtn').disabled = false;
          setStatus(playing ? '正在同步收听' : '已连接主机', playing ? '已重新同步对齐' : '点击下方「开始收听」，再由主机一键声学对齐', playing);
          recordLog('INFO', 'ws-welcome', `clientId=${clientId} codec=${msg.codec || '-'} target=${syncParams.commonTargetMs.toFixed(1)}ms anchor=${syncParams.anchorOffsetMs.toFixed(2)}ms trim=${syncParams.manualTrimMs.toFixed(1)}ms`);
          if (playing) sendJson({ type: 'play-state', playing: true, audioState: audioCtx?.state || 'running' });

          let burst = 0;
          const sendPing = () => sendJson({ type: 'ping', t0: performance.now() });
          sendPing();
          pingTimer = setInterval(() => {
            if (burst < 12 || (burst % 4 === 0)) sendPing();
            burst++;
          }, 125);
          clockPushTimer = setInterval(() => pushClockToWorklet(false), 500);
          telemetryTimer = setInterval(() => {
            telemetryTick++;
            const t = fallbackPlayer ? fallbackPlayer.getTelemetry() : lastTelemetry;
            errorHistory.push(Number.isFinite(t.liveErrorMs) ? t.liveErrorMs : 0);
            if (errorHistory.length > MAX_ERROR_HISTORY) errorHistory.shift();
            renderTelemetry();
            sendJson({
              type: 'telemetry',
              liveErrorMs: t.liveErrorMs,
              ratePpm: t.ratePpm,
              bufferHeadroomMs: t.bufferHeadroomMs,
              clockRttMs: clock.ready ? clock.minRttMs : 0,
              clockJitterMs: clock.jitterMs,
              clockDriftPpm: clock.driftPpm,
              underrunCount: t.underrunCount,
              resyncCount: t.resyncCount,
              routeChanged: routeChangedFlag,
              audioState: audioCtx ? audioCtx.state : 'idle',
            });

            const nowPerf = performance.now();
            if (playing && audioCtx) {
              const ctxT = audioCtx.currentTime;
              if (ctxT > lastCtxTimeSample + 0.005) {
                lastCtxTimeSample = ctxT;
                lastCtxTimeAdvancePerf = nowPerf;
              }
              const receivingAudio = lastAudioPacketPerf > 0 && (nowPerf - lastAudioPacketPerf) < 1500;
              if (audioCtx.state !== 'running' || (mediaAudio && mediaAudio.paused) || audioInterrupted) {
                recoverAudioPlayback('watchdog-inactive');
              } else if (receivingAudio && clock.ready && lastCtxTimeAdvancePerf > 0) {
                const ctxStalledMs = nowPerf - lastCtxTimeAdvancePerf;
                const workletStalledMs = (workletNode && lastWorkletTelemetryPerf > 0)
                  ? (nowPerf - lastWorkletTelemetryPerf)
                  : 0;
                if (ctxStalledMs > 2500 || (workletNode && workletStalledMs > 3500)) {
                  zombieKickCount++;
                  recordLog(
                    'WARN',
                    'audio-stall',
                    `ctxStalled=${ctxStalledMs.toFixed(0)}ms workletStalled=${workletStalledMs.toFixed(0)}ms kicks=${zombieKickCount} mediaPaused=${mediaAudio ? mediaAudio.paused : 'na'}`
                  );
                  lastCtxTimeAdvancePerf = nowPerf;
                  lastWorkletTelemetryPerf = nowPerf;
                  if (zombieKickCount === 1) {
                    recoverAudioPlayback('watchdog-stall-kick', { forceKickMedia: true });
                  } else if (zombieKickCount >= 2) {
                    recreateAudioGraph('watchdog-stall-recreate');
                  }
                }
              }
            }

            const summary = `err=${t.liveErrorMs >= 0 ? '+' : ''}${t.liveErrorMs.toFixed(2)}ms rate=${t.ratePpm >= 0 ? '+' : ''}${t.ratePpm.toFixed(0)}ppm buf=${t.bufferHeadroomMs.toFixed(0)}ms rtt=${clock.ready ? clock.minRttMs.toFixed(1) : '-'}ms jit=${clock.jitterMs.toFixed(1)}ms drift=${clock.driftPpm.toFixed(1)}ppm underrun=${t.underrunCount} resync=${t.resyncCount} ctx=${audioCtx ? `${audioCtx.state}@${audioCtx.currentTime.toFixed(1)}s` : 'idle'} media=${mediaAudio ? (mediaAudio.paused ? 'paused' : 'play') : 'direct'} vis=${document.visibilityState}`;
            if (t.resyncCount > lastLoggedResyncs) {
              recordLog('WARN', 'resync', summary);
            } else if (t.underrunCount > lastLoggedUnderruns) {
              recordLog('WARN', 'underrun', summary);
            } else if (playing && Math.abs(t.liveErrorMs) > 10.0 && (nowPerf - lastHighErrLogPerf > 2000)) {
              lastHighErrLogPerf = nowPerf;
              recordLog('WARN', 'high-err', summary);
            } else if ((playing && telemetryTick % 4 === 0) || (!playing && telemetryTick % 30 === 0)) {
              recordLog('TELEM', 'sync', summary);
            }
            lastLoggedUnderruns = t.underrunCount;
            lastLoggedResyncs = t.resyncCount;
            routeChangedFlag = false;
          }, 500);
          break;

        case 'pong':
          clock.observe(msg.t0, msg.t1, msg.t2, performance.now());
          pushClockToWorklet(false);
          renderTelemetry();
          break;

        case 'sync-params':
          syncParams = {
            commonTargetMs: msg.commonTargetMs ?? syncParams.commonTargetMs,
            anchorOffsetMs: msg.anchorOffsetMs ?? syncParams.anchorOffsetMs,
            manualTrimMs: msg.manualTrimMs ?? syncParams.manualTrimMs,
          };
          if (typeof msg.calibrating === 'boolean') {
            isCalibrating = msg.calibrating;
            applyOutputGain();
            el('calibBanner').hidden = !isCalibrating;
            if (isCalibrating) {
              el('calibBanner').textContent = '正在执行声学对齐脉冲，请保持手机靠近麦克风且物理音量适中…';
            }
          }
          recordLog('INFO', 'sync-params', `target=${syncParams.commonTargetMs.toFixed(1)}ms anchor=${syncParams.anchorOffsetMs.toFixed(2)}ms trim=${syncParams.manualTrimMs.toFixed(1)}ms calib=${isCalibrating} reset=${Boolean(msg.resetTimeline)}`);
          if (msg.resetTimeline) {
            if (isAudioCtxInactive(audioCtx)) {
              await audioCtx.resume().catch(() => {});
            }
            if (playing && mediaAudio && mediaAudio.paused) {
              await mediaAudio.play().catch(() => {});
            }
            if (workletNode) workletNode.port.postMessage({ type: 'reset' });
            if (fallbackPlayer) fallbackPlayer.reset();
            pushClockToWorklet(true);
          }
          if (workletNode) {
            workletNode.port.postMessage({ type: 'sync-params', ...syncParams, calibrating: isCalibrating });
          }
          if (fallbackPlayer) {
            fallbackPlayer.setSyncParams({ ...syncParams, calibrating: isCalibrating });
          }
          renderTelemetry();
          break;

        case 'volume':
          if (Number.isFinite(msg.volume)) remoteVolume = msg.volume;
          if (typeof msg.muted === 'boolean') remoteMuted = msg.muted;
          applyOutputGain();
          recordLog('INFO', 'volume', `vol=${Math.round(remoteVolume * 100)}% muted=${remoteMuted}`);
          break;

        case 'master-volume':
          if (Number.isFinite(msg.volume)) masterVolume = msg.volume;
          if (typeof msg.muted === 'boolean') masterMuted = msg.muted;
          applyOutputGain();
          renderMediaAndMasterVolume();
          break;

        case 'loudness-trim':
          if (Number.isFinite(msg.db)) {
            loudnessTrimDb = Math.max(-12, Math.min(6, msg.db));
            applyOutputGain();
            recordLog('INFO', 'loudness-trim', `db=${loudnessTrimDb >= 0 ? '+' : ''}${loudnessTrimDb.toFixed(1)}dB`);
          }
          break;

        case 'media-state':
          if (msg.media && typeof msg.media === 'object') {
            mediaState = { ...mediaState, ...msg.media };
            renderMediaAndMasterVolume();
          }
          break;

        case 'spatial-config':
          applySpatialConfig(msg);
          recordLog('INFO', 'spatial-cfg', `mode=${spatialConfig.mode} role=${spatialConfig.role} hasSub=${spatialConfig.hasSub} fc=${spatialConfig.crossoverHz}Hz hpf=${spatialConfig.satelliteHpf}`);
          break;

        case 'mic-control':
          await setPhoneMic(Boolean(msg.enable));
          break;

        case 'kicked':
          kicked = true;
          connected = false;
          recordLog('WARN', 'ws-kicked', msg.message || 'kicked by host');
          stopListening();
          renderMediaAndMasterVolume();
          el('listenBtn').disabled = true;
          setStatus('已断开连接', msg.message || '主机端已移除该设备，如需重连请刷新页面');
          break;

        case 'ended':
          connected = false;
          recordLog('INFO', 'ws-ended', 'host shutdown');
          stopListening();
          renderMediaAndMasterVolume();
          setStatus('主机已关闭', '桌面端 RoomStage Lite 已退出，重新打开后再点重连');
          break;
      }
    };

    ws.onclose = (ev) => {
      connected = false;
      clearInterval(pingTimer);
      clearInterval(telemetryTimer);
      clearInterval(clockPushTimer);
      renderMediaAndMasterVolume();
      recordLog('WARN', 'ws-close', `code=${ev.code} reason="${ev.reason || ''}" kicked=${kicked}`);
      if (kicked) return;
      if (ev.code === 1008) {
        setStatus('密钥已失效', '请重新扫描桌面端最新二维码');
        return;
      }
      setStatus('连接断开，正在重连…', '请保持手机与电脑处于同一局域网 Wi-Fi');
      reconnectTimer = setTimeout(connect, 2000);
    };
  }

  el('listenBtn').addEventListener('click', () => {
    if (playing) stopListening();
    else startListening();
  });

  el('mediaPrevBtn').addEventListener('click', () => {
    sendJson({ type: 'media-control', action: 'prev' });
    recordLog('INFO', 'media-cmd', 'prev');
  });
  el('mediaPlayPauseBtn').addEventListener('click', () => {
    sendJson({ type: 'media-control', action: 'play_pause' });
    recordLog('INFO', 'media-cmd', 'play_pause');
  });
  el('mediaNextBtn').addEventListener('click', () => {
    sendJson({ type: 'media-control', action: 'next' });
    recordLog('INFO', 'media-cmd', 'next');
  });

  el('masterMuteBtn').addEventListener('click', () => {
    masterMuted = !masterMuted;
    applyOutputGain();
    renderMediaAndMasterVolume();
    sendJson({ type: 'set-master-volume', volume: masterVolume, muted: masterMuted });
    recordLog('INFO', 'master-vol', `vol=${Math.round(masterVolume * 100)}% muted=${masterMuted}`);
  });

  const masterSlider = el('masterVolSlider');
  masterSlider.addEventListener('pointerdown', () => { draggingMasterVol = true; });
  masterSlider.addEventListener('touchstart', () => { draggingMasterVol = true; }, { passive: true });
  const endMasterDrag = () => { draggingMasterVol = false; };
  window.addEventListener('pointerup', endMasterDrag);
  window.addEventListener('touchend', endMasterDrag);

  masterSlider.addEventListener('input', () => {
    masterVolume = Math.max(0, Math.min(1.5, Number(masterSlider.value) / 100));
    if (masterMuted && masterVolume > 0) masterMuted = false;
    applyOutputGain();
    el('masterVolVal').textContent = `${Math.round(masterVolume * 100)}%`;
    el('masterMuteBtn').textContent = '全局音量';
    el('masterMuteBtn').classList.remove('muted');
    const now = performance.now();
    if (now - lastMasterVolSendPerf >= 50) {
      lastMasterVolSendPerf = now;
      sendJson({ type: 'set-master-volume', volume: masterVolume, muted: masterMuted });
    }
  });
  masterSlider.addEventListener('change', () => {
    draggingMasterVol = false;
    masterVolume = Math.max(0, Math.min(1.5, Number(masterSlider.value) / 100));
    applyOutputGain();
    renderMediaAndMasterVolume();
    sendJson({ type: 'set-master-volume', volume: masterVolume, muted: masterMuted });
    recordLog('INFO', 'master-vol', `vol=${Math.round(masterVolume * 100)}% muted=${masterMuted}`);
  });

  el('bgKeepAlive').addEventListener('change', async () => {
    try { localStorage.setItem(bgKeepAliveKey, el('bgKeepAlive').checked ? '1' : '0'); } catch {}
    const wasPlaying = playing;
    recordLog('INFO', 'bg-route-toggle', `enabled=${el('bgKeepAlive').checked} wasPlaying=${wasPlaying}`);
    if (audioCtx) {
      stopListening();
      await audioCtx.close().catch(() => {});
      audioCtx = null; workletNode = null; fallbackPlayer = null; mediaAudio = null;
      smoothedOffsetMs = null;
    }
    if (wasPlaying) startListening();
  });

  el('exportLogBtn').addEventListener('click', () => { exportDeviceLog(); });
  el('uploadLogBtn').addEventListener('click', () => { uploadDeviceLogToHost(); });
  el('clearLogsBtn').addEventListener('click', () => {
    deviceLogs.length = 0;
    droppedLogs = 0;
    updateLogCountBadge();
    recordLog('INFO', 'log-cleared', 'user cleared device log buffer');
    setLogActionStatus('已清空本机日志缓存');
  });

  document.addEventListener('visibilitychange', () => {
    recordLog('INFO', 'visibility', `state=${document.visibilityState} audio=${audioCtx ? audioCtx.state : 'idle'} mediaPaused=${mediaAudio ? mediaAudio.paused : 'na'} playing=${playing}`);
    if (document.visibilityState === 'visible' && playing) {
      requestWakeLockIfNeeded();
      recoverAudioPlayback('visibility-visible');
      setTimeout(() => recoverAudioPlayback('visibility-visible-followup'), 500);
    }
  });
  window.addEventListener('pagehide', () => recordLog('WARN', 'pagehide', `playing=${playing}`));
  window.addEventListener('pageshow', (e) => {
    recordLog('INFO', 'pageshow', `persisted=${Boolean(e.persisted)} playing=${playing}`);
    if (playing) {
      requestWakeLockIfNeeded();
      recoverAudioPlayback('pageshow');
    }
  });
  window.addEventListener('focus', () => {
    if (playing) {
      requestWakeLockIfNeeded();
      recoverAudioPlayback('window-focus');
    }
  });
  const onGestureRecovery = (e) => {
    if (!playing || !audioCtx) return;
    const listenBtn = el('listenBtn');
    if (listenBtn && e.target && listenBtn.contains(e.target)) return;
    if (audioInterrupted || audioCtx.state !== 'running' || (mediaAudio && mediaAudio.paused)) {
      recoverAudioPlayback('user-gesture', { fromGesture: true });
    }
  };
  document.addEventListener('pointerdown', onGestureRecovery, { passive: true });
  document.addEventListener('touchstart', onGestureRecovery, { passive: true });
  window.addEventListener('online', () => recordLog('INFO', 'network', 'online'));
  window.addEventListener('offline', () => recordLog('WARN', 'network', 'offline'));

  if (navigator.mediaDevices && 'ondevicechange' in navigator.mediaDevices) {
    navigator.mediaDevices.addEventListener('devicechange', () => {
      routeChangedFlag = true;
      recordLog('WARN', 'audio-route', 'mediaDevices devicechange fired');
    });
  }

  connect();
})();
