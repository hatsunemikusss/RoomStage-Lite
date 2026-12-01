'use strict';
(() => {
  const el = id => document.getElementById(id);
  let state = null;
  let qrMode = 'https';
  let ws = null;
  let draggingControl = false;
  let renamingDeviceId = null;
  const calibSelection = new Set();

  let lastLocalKey = '';
  let lastPhonesKey = '';
  let lastHwKey = '';
  let lastManageLocalKey = '';
  let lastManagePhonesKey = '';
  let lastCalibCardsKey = '';
  let noticeTimer = null;
  let vbcableDismissed = false;

  async function openVbcableDownloadPage() {
    const fallbackUrl = state?.hardware?.vbcable_download_url || 'https://vb-audio.com/Cable/';
    try {
      const res = await postJson('/api/open-vbcable-page');
      if (res && res.ok) {
        showNotice(`已在系统浏览器打开 VB-CABLE 官网（${res.url || fallbackUrl}），安装完成后点击「已安装 · 重新检测」即可。`, 6500);
        return;
      }
    } catch (_) {
      // Fallback to window.open below
    }
    window.open(fallbackUrl, '_blank', 'noopener');
  }

  async function postJson(url, body = {}) {
    const res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    return res.json();
  }

  function showNotice(text, autoHideMs = 4500) {
    clearTimeout(noticeTimer);
    if (!text) {
      el('noticeBanner').hidden = true;
      return;
    }
    el('noticeText').textContent = text;
    el('noticeBanner').hidden = false;
    if (autoHideMs > 0) {
      noticeTimer = setTimeout(() => { el('noticeBanner').hidden = true; }, autoHideMs);
    }
  }
  el('noticeClose')?.addEventListener('click', () => showNotice(''));

  function switchTab(tabId) {
    document.querySelectorAll('.nav-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === tabId));
    document.querySelectorAll('.tab-panel').forEach(p => p.classList.toggle('active', p.id === `tab-${tabId}`));
  }

  document.querySelectorAll('.nav-btn').forEach(btn => {
    btn.addEventListener('click', () => switchTab(btn.dataset.tab));
  });
  document.querySelectorAll('.step-pill[data-jump]').forEach(btn => {
    btn.addEventListener('click', () => switchTab(btn.dataset.jump));
  });
  el('gotoDevicesBtn')?.addEventListener('click', () => switchTab('devices'));
  el('showQrJumpBtn')?.addEventListener('click', () => switchTab('overview'));

  document.querySelectorAll('.seg-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      qrMode = btn.dataset.qr;
      document.querySelectorAll('.seg-btn').forEach(b => b.classList.toggle('active', b.dataset.qr === qrMode));
      renderQr();
    });
  });

  // Track slider pointer interactions so live telemetry updates never interrupt user dragging
  window.addEventListener('pointerup', () => { draggingControl = false; });

  const ROLE_OPTIONS = [
    ['L', 'L · 左声道'],
    ['R', 'R · 右声道'],
    ['SUB', 'SUB · 低音'],
    ['C', 'C · 中置'],
    ['SL', 'SL · 左环绕'],
    ['SR', 'SR · 右环绕'],
    ['FULL', 'FULL · 全频'],
  ];

  function renderRoleSelectHtml(deviceId, role) {
    if (state?.spatial?.mode !== 'multi_stereo') return '';
    const r = role || 'FULL';
    const cls = r === 'SUB' ? 'role-select role-sub' : ((r === 'L' || r === 'R') ? 'role-select role-lr' : 'role-select');
    const opts = ROLE_OPTIONS.map(([val, label]) =>
      `<option value="${val}" ${val === r ? 'selected' : ''}>${label}</option>`
    ).join('');
    return `<select class="${cls}" data-role-id="${escapeHtml(deviceId)}" title="声道角色">${opts}</select>`;
  }

  let lastSpatialLoudnessKey = '';
  let lastLoudnessSend = 0;

  function renderSpatialLoudnessSliders(sp) {
    if (draggingControl) return;
    const devs = sp.devices || [];
    const key = JSON.stringify(devs.map(d => [d.device_id, d.device_name, d.role, d.loudness_db]));
    if (key === lastSpatialLoudnessKey) return;
    lastSpatialLoudnessKey = key;

    const box = el('spatialLoudnessList');
    if (!devs.length) {
      box.innerHTML = '<div class="hint">请先启用至少 2 台设备进行响度校准</div>';
      return;
    }
    box.innerHTML = devs.map(d => {
      const db = Number.isFinite(d.loudness_db) ? d.loudness_db : 0.0;
      const rCls = d.role === 'SUB' ? 'loudness-role sub' : (d.role === 'FULL' ? 'loudness-role full' : 'loudness-role');
      const dbText = `${db > 0 ? '+' : ''}${db.toFixed(1)} dB`;
      return `
        <div class="loudness-row">
          <span class="${rCls}">${escapeHtml(d.role)}</span>
          <span class="loudness-name" title="${escapeHtml(d.device_name)}">${escapeHtml(d.device_name)}</span>
          <input type="range" class="loudness-slider" data-id="${escapeHtml(d.device_id)}" min="-12" max="6" step="0.5" value="${db}" />
          <div class="loudness-nudge">
            <button type="button" class="btn tiny ghost loudness-step" data-id="${escapeHtml(d.device_id)}" data-cur="${db}" data-delta="-0.5">-</button>
            <span class="loudness-db-val">${dbText}</span>
            <button type="button" class="btn tiny ghost loudness-step" data-id="${escapeHtml(d.device_id)}" data-cur="${db}" data-delta="0.5">+</button>
          </div>
        </div>
      `;
    }).join('');

    box.querySelectorAll('.loudness-slider').forEach(sl => {
      sl.addEventListener('pointerdown', () => { draggingControl = true; });
      sl.addEventListener('input', () => {
        const val = Number(sl.value);
        const valEl = sl.nextElementSibling?.querySelector('.loudness-db-val');
        if (valEl) valEl.textContent = `${val > 0 ? '+' : ''}${val.toFixed(1)} dB`;
        const now = performance.now();
        if (now - lastLoudnessSend >= 45) {
          lastLoudnessSend = now;
          postJson('/api/spatial/loudness', { device_id: sl.dataset.id, db: val });
        }
      });
      sl.addEventListener('change', async () => {
        draggingControl = false;
        await postJson('/api/spatial/loudness', { device_id: sl.dataset.id, db: Number(sl.value) });
      });
    });

    box.querySelectorAll('.loudness-step').forEach(btn => {
      btn.addEventListener('click', async () => {
        const next = Math.max(-12, Math.min(6, Number(btn.dataset.cur) + Number(btn.dataset.delta)));
        await postJson('/api/spatial/loudness', { device_id: btn.dataset.id, db: next });
      });
    });
  }

  function renderSpatialPanel() {
    const sp = state?.spatial;
    if (!sp) return;
    const isSpatial = sp.mode === 'multi_stereo';

    el('modeWholeHomeBtn').classList.toggle('active', !isSpatial);
    el('modeMultiStereoBtn').classList.toggle('active', isSpatial);
    el('modeMultiStereoBtn').classList.toggle('spatial-on', isSpatial);
    el('spatialWorkbench').hidden = !isSpatial;

    el('spatialModeTitle').textContent = isSpatial ? '多设备立体声模式' : '全屋音响模式';
    const badge = el('spatialSummaryBadge');
    if (!isSpatial) {
      badge.textContent = '所有设备播放完整立体声 (FULL L+R)';
      badge.className = 'tag';
    } else {
      const counts = {};
      for (const d of (sp.devices || [])) counts[d.role] = (counts[d.role] || 0) + 1;
      const order = ['L', 'C', 'R', 'SUB', 'SL', 'SR', 'FULL'];
      const parts = order.filter(r => counts[r]).map(r => (counts[r] > 1 ? `${counts[r]}×${r}` : r));
      const summary = parts.length ? parts.join(' + ') : '等待启用设备';
      badge.textContent = sp.has_sub ? `${summary} · LR24 ${Math.round(sp.crossover_hz)}Hz` : summary;
      badge.className = 'tag ok';
    }

    if (!isSpatial) return;

    document.querySelectorAll('.preset-btn').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.preset === sp.preset);
    });

    if (!draggingControl) {
      el('crossoverSlider').value = String(Math.round(sp.crossover_hz || 120));
    }
    el('crossoverVal').textContent = `${Math.round(sp.crossover_hz || 120)} Hz`;
    el('satHpfCheck').checked = Boolean(sp.satellite_hpf);
    el('spatialCrossoverRow').classList.toggle('dimmed', !sp.has_sub);

    const testingType = sp.testing_type || null;
    const isLooping = testingType === 'loop_lr' || testingType === 'loop_sub';
    el('stopSpatialTestBtn').hidden = !testingType;
    document.querySelectorAll('.spatial-loop-btn').forEach(btn => {
      const active = btn.dataset.test === testingType;
      btn.classList.toggle('running', active);
      if (btn.dataset.test === 'loop_lr') btn.textContent = active ? '● 左↔右校响中' : '左↔右交替校响';
      if (btn.dataset.test === 'loop_sub') btn.textContent = active ? '● 低音↔主箱校响中' : '低音↔主箱校响';
    });
    renderSpatialLoudnessSliders(sp);

    const n = sp.active_count || 0;
    el('spatialHint').textContent = n < 2
      ? '当前仅启用 1 台设备，建议再勾选本机扬声器或扫码接入手机以组建多设备立体声 / 2.1 重低音。'
      : `已激活 ${n} 台设备 · 声学对齐时将自动旁路分频器，确保扫频测量零误差。`;

    // Render crisp Swiss 2D Soundstage SVG
    const slotDevices = { L: [], C: [], R: [], SUB: [], SL: [], SR: [], FULL: [] };
    for (const d of (sp.devices || [])) {
      (slotDevices[d.role] || slotDevices.FULL).push(d.device_name);
    }
    const slots = [
      { id: 'L',   x: 16,  y: 12,  w: 94, h: 40, title: 'L · 左声道' },
      { id: 'C',   x: 123, y: 12,  w: 94, h: 40, title: 'C · 中置' },
      { id: 'R',   x: 230, y: 12,  w: 94, h: 40, title: 'R · 右声道' },
      { id: 'SUB', x: 123, y: 62,  w: 94, h: 36, title: `SUB ≤${Math.round(sp.crossover_hz)}Hz` },
      { id: 'SL',  x: 16,  y: 112, w: 94, h: 40, title: 'SL · 左环绕' },
      { id: 'SR',  x: 230, y: 112, w: 94, h: 40, title: 'SR · 右环绕' },
    ];
    const svgParts = [
      '<circle cx="170" cy="128" r="18" fill="#ffffff" stroke="#b8b5ad" stroke-width="1" stroke-dasharray="3 2"/>',
      '<circle cx="170" cy="128" r="3.5" fill="#111111"/>',
      '<text x="170" y="156" text-anchor="middle" font-size="9" font-family="monospace" fill="#787872">LISTENER · 听音位</text>',
    ];
    const testingStage = sp.testing_stage || null;
    for (const s of slots) {
      const names = slotDevices[s.id];
      const active = names.length > 0;
      const isSub = s.id === 'SUB';
      const isTesting = (
        testingStage === s.id ||
        (testingStage === 'SL_SR' && (s.id === 'SL' || s.id === 'SR')) ||
        (testingStage === 'L_R' && (s.id === 'L' || s.id === 'R'))
      );
      const fill = isTesting ? '#e1261c' : (active ? (isSub ? '#e1261c' : '#111111') : '#ffffff');
      const stroke = isTesting ? '#111111' : (active ? (isSub ? '#e1261c' : '#111111') : '#d5d3cc');
      const strokeW = isTesting ? '2.2' : '1';
      const titleColor = (active || isTesting) ? '#ffffff' : '#787872';
      const subColor = (active || isTesting) ? '#f5f4f0' : '#a8a69e';
      const rawLabel = isTesting
        ? (active ? `● 发声中: ${names[0]}` : '● 测试信号')
        : (active ? (names.length > 1 ? `${names[0]} +${names.length - 1}` : names[0]) : '空闲');
      const shortLabel = rawLabel.length > 11 ? rawLabel.slice(0, 10) + '…' : rawLabel;
      svgParts.push(
        `<rect x="${s.x}" y="${s.y}" width="${s.w}" height="${s.h}" fill="${fill}" stroke="${stroke}" stroke-width="${strokeW}"/>` +
        `<text x="${s.x + s.w / 2}" y="${s.y + 15}" text-anchor="middle" font-size="9" font-weight="700" font-family="monospace" fill="${titleColor}">${escapeHtml(s.title)}</text>` +
        `<text x="${s.x + s.w / 2}" y="${s.y + 30}" text-anchor="middle" font-size="9.5" fill="${subColor}">${escapeHtml(shortLabel)}</text>`
      );
    }
    el('spatialStageSvg').innerHTML = svgParts.join('');
  }
  window.addEventListener('pointercancel', () => { draggingControl = false; });

  function getDisplayName(deviceId, fallbackName) {
    return state?.config?.device_aliases?.[deviceId] || fallbackName;
  }

  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function makeSvgSparkline(values, color = '#111111', symmetric = false) {
    if (!values || values.length < 2) {
      return `<svg class="corr-svg" viewBox="0 0 120 34" preserveAspectRatio="none"><line x1="0" y1="17" x2="120" y2="17" stroke="#d5d3cc" stroke-dasharray="2 2"/></svg>`;
    }
    const w = 120, h = 34;
    let min = symmetric ? -20 : 0;
    let max = symmetric ? 20 : 1;
    if (symmetric) {
      const absMax = Math.max(10, ...values.map(v => Math.abs(v)));
      min = -absMax; max = absMax;
    }
    const pts = values.map((v, i) => {
      const x = (i / (values.length - 1)) * w;
      const norm = Math.max(0, Math.min(1, (v - min) / (max - min || 1)));
      const y = h - norm * (h - 6) - 3;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(' ');
    const guide = symmetric
      ? `<rect x="0" y="${(h / 2 - 3).toFixed(1)}" width="${w}" height="6" fill="#e8f5ec"/><line x1="0" y1="${h / 2}" x2="${w}" y2="${h / 2}" stroke="#9ca3af" stroke-dasharray="2 2"/>`
      : `<line x1="0" y1="${h - 3}" x2="${w}" y2="${h - 3}" stroke="#d5d3cc"/>`;
    return `<svg class="corr-svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">${guide}<polyline fill="none" stroke="${color}" stroke-width="1.6" points="${pts}"/></svg>`;
  }

  async function triggerCalibration(targetIds = null) {
    const body = {
      mic_mode: el('micModeSelect').value,
      mic_device_id: el('micDeviceSelect').value || null,
      bursts_per_device: Number(el('burstsSelect').value) || 3,
    };
    if (targetIds && targetIds.length) body.target_device_ids = targetIds;
    const res = await postJson('/api/calibrate/start', body);
    if (!res.ok && res.message) showNotice(`⚠ ${res.message}`, 6000);
  }

  async function triggerTestTone(deviceId, btn = null) {
    const orig = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; btn.textContent = '试音中…'; }
    try {
      const res = await postJson('/api/device/test-tone', { device_id: deviceId });
      if (res.message) showNotice(res.message, 3500);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = orig; }
    }
  }

  function renderQr() {
    if (!state?.join) return;
    const j = state.join;
    if (qrMode === 'https') {
      el('qrImage').src = j.https_qr;
      el('joinUrlInput').value = j.https_url;
      el('qrTip').textContent = '推荐 HTTPS：解锁 AudioWorklet 亚毫秒精确同步与手机参考麦克风。首次扫码点「高级 → 继续访问」即可。';
    } else if (qrMode === 'http') {
      el('qrImage').src = j.http_qr;
      el('joinUrlInput').value = j.http_url;
      el('qrTip').textContent = 'HTTP 兼容模式无需信任证书，使用精确调度播放器（需使用电脑本机麦克风执行声学对齐）。';
    } else {
      el('qrImage').src = j.mdns_qr;
      el('joinUrlInput').value = j.mdns_url;
      el('qrTip').textContent = '固定 .local 域名入口（依赖局域网 mDNS）；若路由器禁用组播请切回 HTTPS。';
    }
    el('caDownloadLink').href = j.ca_url;
  }

  function renderHardwareSelects() {
    if (!state?.hardware) return;
    const hwKey = JSON.stringify({
      c: state.hardware.capture.map(x => x.id),
      m: state.hardware.microphones.map(x => x.id),
      l: state.hardware.lan_interfaces.map(x => x.ip),
      p: state.phones.map(x => `${x.client_id}:${x.mic_capable}:${x.name}`),
      mode: el('micModeSelect').value,
    });
    if (hwKey === lastHwKey) return;
    lastHwKey = hwKey;

    el('captureSelect').innerHTML = state.hardware.capture.map(d =>
      `<option value="${escapeHtml(d.id)}" ${d.id === state.config.preferred_capture_device ? 'selected' : ''}>${escapeHtml(d.name)}${d.is_virtual_cable ? ' [虚拟声卡推荐]' : ''}</option>`
    ).join('');

    el('lanSelect').innerHTML = state.hardware.lan_interfaces.map(i =>
      `<option value="${escapeHtml(i.ip)}" ${i.ip === state.config.selected_lan_ip ? 'selected' : ''}>${escapeHtml(i.ip)} — ${escapeHtml(i.name)}</option>`
    ).join('');

    const micSel = el('micDeviceSelect');
    if (el('micModeSelect').value === 'phone') {
      const micPhones = state.phones.filter(p => p.mic_capable);
      micSel.innerHTML = micPhones.length
        ? micPhones.map(p => `<option value="${escapeHtml(p.client_id)}">${escapeHtml(p.name)} (${escapeHtml(p.ip)})</option>`).join('')
        : '<option value="">暂无支持麦克风的 HTTPS 手机（请用手机扫 HTTPS 码）</option>';
    } else {
      micSel.innerHTML = state.hardware.microphones.map(m =>
        `<option value="${escapeHtml(m.id)}" ${m.id === state.config.preferred_mic_device ? 'selected' : ''}>${escapeHtml(m.name)}${m.is_default ? ' (默认)' : ''}</option>`
      ).join('') || '<option value="">未检测到电脑麦克风</option>';
    }
  }

  function renderLocalOutputsOverview() {
    if (!state?.hardware || draggingControl) return;
    const syncMap = Object.fromEntries((state.sync?.devices || []).map(d => [d.device_id, d]));
    const calCache = state.config?.calibration_cache || {};
    const selectedSet = new Set(state.config.selected_local_outputs || []);
    const physicalRenders = state.hardware.render.filter(d => !d.is_virtual_cable);
    const spMode = state.spatial?.mode || 'whole_home';
    const spRoles = state.spatial?.roles || {};
    const key = JSON.stringify({
      spMode,
      list: physicalRenders.map(d => [
        d.id,
        getDisplayName(d.id, d.name),
        selectedSet.has(d.id),
        spRoles[d.id] || 'FULL',
        syncMap[d.id]?.calibrated ?? Boolean(calCache[d.id]),
        syncMap[d.id]?.measured_acoustic_ms ?? calCache[d.id]?.measured_acoustic_ms,
        state.config.local_volumes?.[d.id],
        state.config.local_muted?.[d.id],
      ]),
    });
    const box = el('localOutputsList');
    if (document.activeElement && box.contains(document.activeElement) && document.activeElement.tagName === 'SELECT') {
      return;
    }
    if (key === lastLocalKey) return;
    lastLocalKey = key;

    if (!physicalRenders.length) {
      box.innerHTML = '<div class="hint" style="padding:10px 0">未检测到物理音频输出设备</div>';
      return;
    }
    box.innerHTML = physicalRenders.map(d => {
      const checked = selectedSet.has(d.id);
      const sd = syncMap[d.id] || calCache[d.id];
      const vol = Math.round(((state.config.local_volumes?.[d.id] ?? 1.0)) * 100);
      const muted = Boolean(state.config.local_muted?.[d.id]);
      const badge = sd?.measured_acoustic_ms != null && (syncMap[d.id]?.calibrated || calCache[d.id])
        ? `<span class="tag ok">${Number(sd.measured_acoustic_ms).toFixed(1)} ms</span>`
        : `<span class="tag">未标定</span>`;
      const roleSel = checked ? renderRoleSelectHtml(d.id, spRoles[d.id]) : '';
      return `
        <div class="flat-row ${checked ? 'selected' : ''}">
          <label class="row-left" style="cursor:pointer">
            <input type="checkbox" class="local-out-check" data-id="${escapeHtml(d.id)}" ${checked ? 'checked' : ''} />
            <div>
              <div class="row-title">${escapeHtml(getDisplayName(d.id, d.name))}</div>
              <div class="row-sub">${d.default_sample_rate}Hz · ${muted ? 'MUTE' : vol + '%'}</div>
            </div>
          </label>
          <div class="row-right">
            ${roleSel}
            ${badge}
            <input type="range" class="vol-mini" data-id="${escapeHtml(d.id)}" min="0" max="150" value="${vol}" title="音量 ${vol}%" />
          </div>
        </div>
      `;
    }).join('');

    box.querySelectorAll('.local-out-check').forEach(chk => {
      chk.addEventListener('change', async () => {
        const ids = Array.from(box.querySelectorAll('.local-out-check:checked')).map(c => c.dataset.id);
        await postJson('/api/local-outputs', { device_ids: ids });
      });
    });
    box.querySelectorAll('.role-select').forEach(sel => {
      sel.addEventListener('change', async () => {
        sel.blur();
        await postJson('/api/spatial/role', { device_id: sel.dataset.roleId, role: sel.value });
      });
    });
    box.querySelectorAll('.vol-mini').forEach(sl => {
      sl.addEventListener('pointerdown', () => { draggingControl = true; });
      sl.addEventListener('input', async () => {
        await postJson('/api/local-volume', { device_id: sl.dataset.id, volume: Number(sl.value) / 100, muted: false });
      });
    });
  }

  function renderPhonesOverview() {
    if (draggingControl) return;
    const phones = state?.phones || [];
    el('phoneCount').textContent = String(phones.length);
    el('sidePhones').textContent = String(phones.length);
    const syncMap = Object.fromEntries((state.sync?.devices || []).map(d => [d.device_id, d]));
    const calCache = state.config?.calibration_cache || {};
    const spMode = state.spatial?.mode || 'whole_home';
    const spRoles = state.spatial?.roles || {};
    const box = el('phonesList');

    // Update live telemetry text in place so 500ms error updates NEVER rebuild DOM or close open <select> menus!
    const updateTrackLinesInPlace = () => {
      for (const p of phones) {
        const node = box.querySelector(`.row-track[data-track-id="${CSS.escape(p.client_id)}"]`);
        if (!node) continue;
        const sd = syncMap[p.client_id];
        const trackText = sd
          ? `${sd.health} · 误差 ${sd.live_error_ms >= 0 ? '+' : ''}${sd.live_error_ms.toFixed(1)}ms`
          : (p.playing ? '收听中' : '未点开始收听');
        const trackCls = sd?.recalibrate_recommended ? 'warn' : (p.playing ? 'live' : '');
        node.textContent = trackText;
        node.className = `row-track ${trackCls}`;
      }
    };

    const key = JSON.stringify({
      spMode,
      list: phones.map(p => [
        p.client_id, p.name, p.playing, p.volume, p.muted, p.has_worklet, p.audio_state,
        spRoles[p.client_id] || 'FULL',
        syncMap[p.client_id]?.calibrated ?? Boolean(calCache[p.client_id]),
        syncMap[p.client_id]?.anchor_offset_ms ?? calCache[p.client_id]?.anchor_offset_ms,
      ]),
    });

    if (key === lastPhonesKey) {
      updateTrackLinesInPlace();
      return;
    }
    if (document.activeElement && box.contains(document.activeElement) && document.activeElement.tagName === 'SELECT') {
      updateTrackLinesInPlace();
      return;
    }
    lastPhonesKey = key;

    if (!phones.length) {
      box.innerHTML = '<div class="hint" style="padding:10px 0">暂无手机接入 · 请用手机浏览器扫描右侧二维码</div>';
      return;
    }
    box.innerHTML = phones.map(p => {
      const sd = syncMap[p.client_id];
      const cached = calCache[p.client_id];
      const isCal = Boolean(sd?.calibrated || cached);
      const anchorMs = sd?.calibrated ? sd.anchor_offset_ms : cached?.anchor_offset_ms;
      const volPct = Math.round((p.volume ?? 1.0) * 100);
      const calBadge = isCal
        ? `<span class="tag ok" title="已标定声学锚点 ${anchorMs != null ? (anchorMs >= 0 ? '+' : '') + Number(anchorMs).toFixed(1) + 'ms' : ''}">已标定${anchorMs != null ? ' ' + (anchorMs >= 0 ? '+' : '') + Math.round(anchorMs) + 'ms' : ''}</span>`
        : `<span class="tag">未标定</span>`;
      const roleSel = renderRoleSelectHtml(p.client_id, spRoles[p.client_id]);
      const trackText = sd
        ? `${sd.health} · 误差 ${sd.live_error_ms >= 0 ? '+' : ''}${sd.live_error_ms.toFixed(1)}ms`
        : (p.playing ? '收听中' : '未点开始收听');
      const trackCls = sd?.recalibrate_recommended ? 'warn' : (p.playing ? 'live' : '');
      return `
        <div class="flat-row ${p.playing ? 'selected' : ''}">
          <div class="row-left">
            <div>
              <div class="row-title">${escapeHtml(p.name)}</div>
              <div class="row-sub">${escapeHtml(p.ip)} · ${p.has_worklet ? 'WORKLET' : 'HTTP'} · ${p.muted ? 'MUTE' : volPct + '%'}</div>
              <div class="row-track ${trackCls}" data-track-id="${escapeHtml(p.client_id)}">${escapeHtml(trackText)}</div>
            </div>
          </div>
          <div class="row-right">
            ${roleSel}
            ${calBadge}
            <input type="range" class="vol-mini phone-vol-mini" data-id="${escapeHtml(p.client_id)}" min="0" max="150" value="${volPct}" title="手机音量 ${volPct}%" />
          </div>
        </div>
      `;
    }).join('');

    box.querySelectorAll('.role-select').forEach(sel => {
      sel.addEventListener('change', async () => {
        sel.blur();
        await postJson('/api/spatial/role', { device_id: sel.dataset.roleId, role: sel.value });
      });
    });

    box.querySelectorAll('.phone-vol-mini').forEach(sl => {
      sl.addEventListener('pointerdown', () => { draggingControl = true; });
      sl.addEventListener('input', async () => {
        await postJson('/api/phone-volume', { device_id: sl.dataset.id, volume: Number(sl.value) / 100, muted: false });
      });
    });
  }

  function renderInlineTitle(id, displayName, checkboxHtml = '') {
    if (renamingDeviceId === id) {
      return `
        <div class="rename-inline">
          ${checkboxHtml}
          <input type="text" class="rename-input" data-id="${escapeHtml(id)}" value="${escapeHtml(displayName)}" maxlength="48" />
          <button class="btn tiny dark rename-save" data-id="${escapeHtml(id)}">✓</button>
          <button class="btn tiny ghost rename-cancel">×</button>
        </div>
      `;
    }
    return `<div class="mixer-title">${checkboxHtml}<span>${escapeHtml(displayName)}</span></div>`;
  }

  function bindRenameEvents(container) {
    container.querySelectorAll('.rename-input').forEach(inp => {
      inp.focus();
      inp.select();
      inp.addEventListener('keydown', async (ev) => {
        if (ev.key === 'Enter') {
          const val = inp.value.trim();
          renamingDeviceId = null;
          if (val) await postJson('/api/device/rename', { device_id: inp.dataset.id, name: val });
          else { lastManagePhonesKey = ''; lastManageLocalKey = ''; renderDeviceManagement(); }
        } else if (ev.key === 'Escape') {
          renamingDeviceId = null;
          lastManagePhonesKey = ''; lastManageLocalKey = '';
          renderDeviceManagement();
        }
      });
    });
    container.querySelectorAll('.rename-save').forEach(btn => {
      btn.addEventListener('click', async () => {
        const inp = container.querySelector(`.rename-input[data-id="${CSS.escape(btn.dataset.id)}"]`);
        const val = inp ? inp.value.trim() : '';
        renamingDeviceId = null;
        if (val) await postJson('/api/device/rename', { device_id: btn.dataset.id, name: val });
      });
    });
    container.querySelectorAll('.rename-cancel').forEach(btn => {
      btn.addEventListener('click', () => {
        renamingDeviceId = null;
        lastManagePhonesKey = ''; lastManageLocalKey = '';
        renderDeviceManagement();
      });
    });
  }

  // TAB 02: Connected Device Management
  function renderDeviceManagement() {
    if (!state?.hardware || draggingControl) return;
    const syncMap = Object.fromEntries((state.sync?.devices || []).map(d => [d.device_id, d]));
    const calCache = state.config?.calibration_cache || {};
    const phones = state.phones || [];

    // 2A. Phones
    const pKey = JSON.stringify({
      renaming: renamingDeviceId,
      list: phones.map(p => [
        p.client_id, p.name, p.playing, p.volume, p.muted, p.audio_state, p.has_worklet,
        syncMap[p.client_id]?.calibrated, syncMap[p.client_id]?.anchor_offset_ms, syncMap[p.client_id]?.manual_trim_ms,
      ]),
    });
    if (pKey !== lastManagePhonesKey) {
      lastManagePhonesKey = pKey;
      const box = el('managePhonesList');
      if (!phones.length) {
        box.innerHTML = '<div class="hint">尚无已连接的外部手机。请点击右上角「+ 扫码添加手机」。</div>';
      } else {
        box.innerHTML = phones.map(p => {
          const sd = syncMap[p.client_id];
          const volPct = Math.round((p.volume ?? 1.0) * 100);
          const trimMs = Math.round(sd?.manual_trim_ms ?? state.config.local_trims_ms?.[p.client_id] ?? 0);
          const audioTag = !p.playing
            ? '<span class="tag warn">未点收听</span>'
            : (p.audio_state === 'suspended' ? '<span class="tag warn">音频挂起</span>' : '<span class="tag ok">LIVE</span>');
          const calInfo = sd?.calibrated
            ? `锚点 Δ=${sd.anchor_offset_ms >= 0 ? '+' : ''}${sd.anchor_offset_ms.toFixed(1)}ms`
            : '尚未声学校准';
          return `
            <div class="mixer-card ${p.playing ? 'active-card' : ''}">
              <div class="mixer-head">
                ${renderInlineTitle(p.client_id, p.name)}
                <div style="display:flex;gap:5px;align-items:center">
                  ${audioTag}
                  <span class="tag">${p.has_worklet ? 'WORKLET' : 'HTTP'}</span>
                </div>
              </div>
              <div class="row-sub">${escapeHtml(p.ip)} · ${calInfo}${p.mic_capable ? ' · 可作参考麦' : ''}</div>
              <div class="fader-row">
                <span class="fader-label">音量</span>
                <input type="range" class="m-phone-vol" data-id="${escapeHtml(p.client_id)}" min="0" max="150" value="${volPct}" />
                <span class="fader-val">${p.muted ? 'MUTE' : volPct + '%'}</span>
              </div>
              <div class="fader-row">
                <span class="fader-label">微调</span>
                <input type="range" class="m-dev-trim" data-id="${escapeHtml(p.client_id)}" min="-80" max="80" step="1" value="${trimMs}" />
                <div class="nudge-group">
                  <button class="btn tiny ghost" data-action="trim-nudge" data-id="${escapeHtml(p.client_id)}" data-cur="${trimMs}" data-delta="-1">-1</button>
                  <span class="fader-val" style="min-width:42px">${trimMs >= 0 ? '+' : ''}${trimMs}ms</span>
                  <button class="btn tiny ghost" data-action="trim-nudge" data-id="${escapeHtml(p.client_id)}" data-cur="${trimMs}" data-delta="1">+1</button>
                </div>
              </div>
              <div class="mixer-actions">
                <button class="btn small ${p.muted ? 'muted-on' : 'outline'}" data-action="phone-mute" data-id="${escapeHtml(p.client_id)}" data-muted="${p.muted}" data-vol="${p.volume ?? 1}">${p.muted ? '已静音' : '静音'}</button>
                <button class="btn small outline" data-action="test-tone" data-id="${escapeHtml(p.client_id)}">试音</button>
                <button class="btn small dark" data-action="solo-cal" data-id="${escapeHtml(p.client_id)}">单独校准</button>
                <button class="btn small ghost" data-action="rename" data-id="${escapeHtml(p.client_id)}">改名</button>
                <button class="btn small danger" data-action="disconnect" data-id="${escapeHtml(p.client_id)}" style="margin-left:auto">断开</button>
              </div>
            </div>
          `;
        }).join('');

        bindRenameEvents(box);
        box.querySelectorAll('.m-phone-vol').forEach(sl => {
          sl.addEventListener('pointerdown', () => { draggingControl = true; });
          sl.addEventListener('input', async () => {
            const val = Number(sl.value);
            sl.nextElementSibling.textContent = `${val}%`;
            await postJson('/api/phone-volume', { device_id: sl.dataset.id, volume: val / 100, muted: false });
          });
        });
        box.querySelectorAll('.m-dev-trim').forEach(sl => {
          sl.addEventListener('pointerdown', () => { draggingControl = true; });
          sl.addEventListener('change', async () => {
            draggingControl = false;
            await postJson('/api/trim', { device_id: sl.dataset.id, trim_ms: Number(sl.value) });
          });
        });
        box.querySelectorAll('button[data-action]').forEach(btn => {
          btn.addEventListener('click', async () => {
            const id = btn.dataset.id;
            const act = btn.dataset.action;
            if (act === 'phone-mute') {
              await postJson('/api/phone-volume', { device_id: id, volume: Number(btn.dataset.vol), muted: btn.dataset.muted !== 'true' });
            } else if (act === 'trim-nudge') {
              await postJson('/api/trim', { device_id: id, trim_ms: Number(btn.dataset.cur) + Number(btn.dataset.delta) });
            } else if (act === 'test-tone') {
              await triggerTestTone(id, btn);
            } else if (act === 'solo-cal') {
              switchTab('calibrate');
              await triggerCalibration([id]);
            } else if (act === 'rename') {
              renamingDeviceId = id;
              lastManagePhonesKey = '';
              renderDeviceManagement();
            } else if (act === 'disconnect') {
              await postJson('/api/device/disconnect', { device_id: id });
            }
          });
        });
      }
    }

    // 2B. Local PC Outputs
    const selectedSet = new Set(state.config.selected_local_outputs || []);
    const physicalRenders = state.hardware.render.filter(d => !d.is_virtual_cable);
    const lKey = JSON.stringify({
      renaming: renamingDeviceId,
      list: physicalRenders.map(d => [
        d.id, getDisplayName(d.id, d.name), selectedSet.has(d.id),
        state.config.local_volumes?.[d.id], state.config.local_muted?.[d.id],
        state.config.local_trims_ms?.[d.id],
        syncMap[d.id]?.calibrated ?? Boolean(calCache[d.id]),
        syncMap[d.id]?.measured_acoustic_ms ?? calCache[d.id]?.measured_acoustic_ms,
      ]),
    });
    if (lKey !== lastManageLocalKey) {
      lastManageLocalKey = lKey;
      const box = el('manageLocalList');
      box.innerHTML = physicalRenders.map(d => {
        const checked = selectedSet.has(d.id);
        const volPct = Math.round(((state.config.local_volumes?.[d.id] ?? 1.0)) * 100);
        const muted = Boolean(state.config.local_muted?.[d.id]);
        const trimMs = Math.round(syncMap[d.id]?.manual_trim_ms ?? state.config.local_trims_ms?.[d.id] ?? 0);
        const cal = syncMap[d.id] || calCache[d.id];
        const calBadge = cal?.measured_acoustic_ms != null && (syncMap[d.id]?.calibrated || calCache[d.id])
          ? `<span class="tag ok">${Number(cal.measured_acoustic_ms).toFixed(1)} ms</span>`
          : `<span class="tag">未标定</span>`;
        const chkHtml = `<input type="checkbox" class="m-local-check" data-id="${escapeHtml(d.id)}" ${checked ? 'checked' : ''} />`;
        return `
          <div class="mixer-card ${checked ? 'active-card' : ''}">
            <div class="mixer-head">
              ${renderInlineTitle(d.id, getDisplayName(d.id, d.name), chkHtml)}
              ${calBadge}
            </div>
            <div class="row-sub">${d.default_sample_rate}Hz · ${d.is_default ? '系统默认扬声器' : '本机 WASAPI 输出'}</div>
            <div class="fader-row">
              <span class="fader-label">音量</span>
              <input type="range" class="m-local-vol" data-id="${escapeHtml(d.id)}" min="0" max="150" value="${volPct}" />
              <span class="fader-val">${muted ? 'MUTE' : volPct + '%'}</span>
            </div>
            <div class="fader-row">
              <span class="fader-label">微调</span>
              <input type="range" class="m-local-trim" data-id="${escapeHtml(d.id)}" min="-80" max="80" step="1" value="${trimMs}" />
              <div class="nudge-group">
                <button class="btn tiny ghost" data-action="trim-nudge" data-id="${escapeHtml(d.id)}" data-cur="${trimMs}" data-delta="-1">-1</button>
                <span class="fader-val" style="min-width:42px">${trimMs >= 0 ? '+' : ''}${trimMs}ms</span>
                <button class="btn tiny ghost" data-action="trim-nudge" data-id="${escapeHtml(d.id)}" data-cur="${trimMs}" data-delta="1">+1</button>
              </div>
            </div>
            <div class="mixer-actions">
              <button class="btn small ${muted ? 'muted-on' : 'outline'}" data-action="local-mute" data-id="${escapeHtml(d.id)}" data-muted="${muted}" data-vol="${volPct / 100}">${muted ? '已静音' : '静音'}</button>
              <button class="btn small outline" data-action="test-tone" data-id="${escapeHtml(d.id)}">试音</button>
              <button class="btn small dark" data-action="solo-cal" data-id="${escapeHtml(d.id)}">单独校准</button>
              <button class="btn small ghost" data-action="rename" data-id="${escapeHtml(d.id)}">改名</button>
            </div>
          </div>
        `;
      }).join('');

      bindRenameEvents(box);
      box.querySelectorAll('.m-local-check').forEach(chk => {
        chk.addEventListener('change', async () => {
          const ids = Array.from(box.querySelectorAll('.m-local-check:checked')).map(c => c.dataset.id);
          await postJson('/api/local-outputs', { device_ids: ids });
        });
      });
      box.querySelectorAll('.m-local-vol').forEach(sl => {
        sl.addEventListener('pointerdown', () => { draggingControl = true; });
        sl.addEventListener('input', async () => {
          const val = Number(sl.value);
          sl.nextElementSibling.textContent = `${val}%`;
          await postJson('/api/local-volume', { device_id: sl.dataset.id, volume: val / 100, muted: false });
        });
      });
      box.querySelectorAll('.m-local-trim').forEach(sl => {
        sl.addEventListener('pointerdown', () => { draggingControl = true; });
        sl.addEventListener('change', async () => {
          draggingControl = false;
          await postJson('/api/trim', { device_id: sl.dataset.id, trim_ms: Number(sl.value) });
        });
      });
      box.querySelectorAll('button[data-action]').forEach(btn => {
        btn.addEventListener('click', async () => {
          const id = btn.dataset.id;
          const act = btn.dataset.action;
          if (act === 'local-mute') {
            await postJson('/api/local-volume', { device_id: id, volume: Number(btn.dataset.vol), muted: btn.dataset.muted !== 'true' });
          } else if (act === 'trim-nudge') {
            await postJson('/api/trim', { device_id: id, trim_ms: Number(btn.dataset.cur) + Number(btn.dataset.delta) });
          } else if (act === 'test-tone') {
            await triggerTestTone(id, btn);
          } else if (act === 'solo-cal') {
            switchTab('calibrate');
            await triggerCalibration([id]);
          } else if (act === 'rename') {
            renamingDeviceId = id;
            lastManageLocalKey = '';
            renderDeviceManagement();
          }
        });
      });
    }
  }

  // TAB 03: Per-Device Acoustic Calibration Workbench
  function renderCalibration() {
    const c = state?.calibration;
    if (!c || !state?.hardware) return;
    const pct = Math.round((c.progress || 0) * 100);
    el('calibMsg').textContent = c.error ? `⚠ ${c.error}` : c.message;
    el('calibPct').textContent = `${pct}%`;
    el('calibProgress').style.width = `${pct}%`;
    el('micMeter').style.width = `${Math.min(100, Math.round((c.mic_rms || 0) * 450))}%`;
    el('startCalibBtn').disabled = c.running;
    el('calibSelectedBtn').disabled = c.running;
    el('verifyClicksBtn').disabled = c.running;
    el('cancelCalibBtn').hidden = !c.running;

    const selectedSet = new Set(state.config.selected_local_outputs || []);
    const liveResultMap = Object.fromEntries((c.results || []).map(r => [r.device_id, r]));
    const syncMap = Object.fromEntries((state.sync?.devices || []).map(d => [d.device_id, d]));
    const cacheMap = state.config?.calibration_cache || {};

    const cards = [];
    for (const d of state.hardware.render.filter(x => !x.is_virtual_cable && selectedSet.has(x.id))) {
      cards.push({
        device_id: d.id,
        device_name: getDisplayName(d.id, d.name),
        device_type: 'local',
        statusNote: `${d.default_sample_rate}Hz 本机输出`,
      });
    }
    for (const p of state.phones || []) {
      cards.push({
        device_id: p.client_id,
        device_name: p.name,
        device_type: 'phone',
        statusNote: !p.playing
          ? '⚠ 手机尚未点「开始收听」'
          : (p.audio_state === 'suspended' ? '⚠ 手机音频挂起，请轻点手机页面' : `${p.ip} · ${p.has_worklet ? 'WORKLET' : 'HTTP'}`),
      });
    }

    const cardsKey = JSON.stringify({
      running: c.running,
      cur: c.current_device,
      sel: [...calibSelection].sort(),
      cards,
      res: cards.map(x => {
        const r = liveResultMap[x.device_id] || cacheMap[x.device_id];
        return r ? [r.detected, r.measured_latency_ms ?? r.measured_acoustic_ms, r.anchor_offset_ms, r.snr_db, r.spread_ms, r.confidence] : null;
      }),
    });
    if (cardsKey === lastCalibCardsKey) return;
    lastCalibCardsKey = cardsKey;

    const box = el('calibDevicesGrid');
    if (!cards.length) {
      box.innerHTML = '<div class="hint">尚无待校准设备。请在「01 总览」或「02 已连接设备」中勾选本机输出设备或扫码接入手机。</div>';
      return;
    }

    box.innerHTML = cards.map(item => {
      const liveR = liveResultMap[item.device_id];
      const sd = syncMap[item.device_id];
      const cached = cacheMap[item.device_id];
      const detected = liveR ? liveR.detected : Boolean(sd?.calibrated || cached);
      const latMs = liveR ? liveR.measured_latency_ms : (sd?.calibrated ? sd.measured_acoustic_ms : cached?.measured_acoustic_ms);
      const anchorMs = liveR ? liveR.anchor_offset_ms : (sd?.calibrated ? sd.anchor_offset_ms : cached?.anchor_offset_ms ?? 0);
      const snrDb = liveR ? liveR.snr_db : (sd?.snr_db || cached?.snr_db || 0);
      const spreadMs = liveR ? liveR.spread_ms : (sd?.spread_ms || cached?.spread_ms || 0);
      const conf = liveR ? liveR.confidence : (sd?.confidence || cached?.confidence || 0);
      const preview = liveR?.correlation_preview || [];
      const isCurrent = c.running && c.current_device === item.device_name;
      const isChecked = calibSelection.has(item.device_id);
      const pillHtml = isCurrent
        ? '<span class="tag bad">正在测距…</span>'
        : detected
          ? `<span class="tag ok">置信 ${Math.round(conf * 100)}%</span>`
          : (liveR && !liveR.detected ? '<span class="tag bad">未检测到</span>' : '<span class="tag">待标定</span>');
      const noteText = liveR?.note || item.statusNote;

      return `
        <div class="calib-card ${isCurrent ? 'measuring' : ''}">
          <div class="calib-head">
            <label class="calib-title" style="cursor:pointer">
              <input type="checkbox" class="calib-pick" data-id="${escapeHtml(item.device_id)}" ${isChecked ? 'checked' : ''} />
              <div>
                <div>${escapeHtml(item.device_name)}</div>
                <div class="row-sub">${item.device_type === 'local' ? 'LOCAL' : 'PHONE'} · ${escapeHtml(item.statusNote)}</div>
              </div>
            </label>
            ${pillHtml}
          </div>
          ${makeSvgSparkline(preview, detected ? '#e1261c' : '#9ca3af', false)}
          <div class="calib-metrics">
            <div><span>PHYSICAL</span><strong>${detected && latMs != null ? Number(latMs).toFixed(1) + ' ms' : '—'}</strong></div>
            <div><span>ANCHOR Δ</span><strong>${item.device_type === 'phone' && detected ? (anchorMs >= 0 ? '+' : '') + Number(anchorMs).toFixed(1) + ' ms' : 'DIRECT'}</strong></div>
            <div><span>SNR / SPREAD</span><strong>${snrDb ? snrDb.toFixed(0) + 'dB / ±' + spreadMs.toFixed(1) : '—'}</strong></div>
          </div>
          <div class="row-sub">${escapeHtml(noteText)}</div>
          <div class="calib-foot">
            <button class="btn small dark solo-cal-btn" data-id="${escapeHtml(item.device_id)}" ${c.running ? 'disabled' : ''}>单独校准</button>
            <button class="btn small outline solo-tone-btn" data-id="${escapeHtml(item.device_id)}" ${c.running ? 'disabled' : ''}>单台试音</button>
          </div>
        </div>
      `;
    }).join('');

    box.querySelectorAll('.calib-pick').forEach(chk => {
      chk.addEventListener('change', () => {
        if (chk.checked) calibSelection.add(chk.dataset.id);
        else calibSelection.delete(chk.dataset.id);
      });
    });
    box.querySelectorAll('.solo-cal-btn').forEach(btn => {
      btn.addEventListener('click', () => triggerCalibration([btn.dataset.id]));
    });
    box.querySelectorAll('.solo-tone-btn').forEach(btn => {
      btn.addEventListener('click', () => triggerTestTone(btn.dataset.id, btn));
    });
  }

  // TAB 04: Real-Time Telemetry Table
  function renderTelemetryTable() {
    const sync = state?.sync;
    if (!sync || draggingControl) return;
    el('sideTarget').textContent = String(sync.common_target_ms);
    el('heroTarget').textContent = String(sync.common_target_ms);
    el('heroTargetSub').textContent = `最慢设备基准 + ${sync.safety_margin_ms}ms 抗抖动余量`;
    el('marginVal').textContent = `${sync.safety_margin_ms} ms`;
    el('marginSlider').value = String(sync.safety_margin_ms);

    const tbody = el('telemetryBody');
    if (!sync.devices.length) {
      tbody.innerHTML = '<tr><td colspan="10" class="hint" style="padding:16px">尚无活跃同步设备。请先在「01 总览」勾选本机输出或让手机扫码加入。</td></tr>';
      return;
    }
    tbody.innerHTML = sync.devices.map(d => {
      const tagCls = d.recalibrate_recommended ? 'warn' : (Math.abs(d.live_error_ms) <= 3 && d.calibrated ? 'ok' : '');
      const netCol = d.device_type === 'phone'
        ? `${Math.round(d.buffer_headroom_ms)}ms / ${d.clock_rtt_ms.toFixed(1)}ms`
        : `WASAPI (欠载 ${d.underrun_count})`;
      return `
        <tr>
          <td><strong>${escapeHtml(getDisplayName(d.device_id, d.device_name))}</strong></td>
          <td><span class="tag">${d.device_type === 'local' ? 'LOCAL' : 'PHONE'}</span></td>
          <td>${d.calibrated ? d.measured_acoustic_ms.toFixed(1) + ' ms' : '<span class="hint">未标定</span>'}</td>
          <td>${d.device_type === 'phone' ? (d.anchor_offset_ms >= 0 ? '+' : '') + d.anchor_offset_ms.toFixed(1) + ' ms' : '—'}</td>
          <td>
            <div class="trim-cell">
              <input type="range" class="trim-slider" data-id="${escapeHtml(d.device_id)}" min="-80" max="80" step="1" value="${Math.round(d.manual_trim_ms)}" />
              <span>${d.manual_trim_ms >= 0 ? '+' : ''}${Math.round(d.manual_trim_ms)}ms</span>
            </div>
          </td>
          <td><strong>${d.live_error_ms >= 0 ? '+' : ''}${d.live_error_ms.toFixed(1)} ms</strong></td>
          <td style="width:128px">${makeSvgSparkline(d.error_history, '#15803d', true)}</td>
          <td>${d.rate_ppm >= 0 ? '+' : ''}${d.rate_ppm.toFixed(0)} ppm</td>
          <td>${netCol}</td>
          <td><span class="tag ${tagCls}">${escapeHtml(d.health)}</span></td>
        </tr>
      `;
    }).join('');

    tbody.querySelectorAll('.trim-slider').forEach(sl => {
      sl.addEventListener('pointerdown', () => { draggingControl = true; });
      sl.addEventListener('change', async () => {
        draggingControl = false;
        await postJson('/api/trim', { device_id: sl.dataset.id, trim_ms: Number(sl.value) });
      });
    });
  }

  function renderAll() {
    if (!state) return;
    const btn = el('broadcastBtn');
    btn.textContent = state.broadcasting ? '停止同步播放' : '开始同步播放';
    btn.classList.toggle('running', state.broadcasting);

    // Top 3-step live readiness strip + Hero KPIs
    const localCount = (state.config.selected_local_outputs || []).length;
    const phoneCount = (state.phones || []).length;
    const totalCount = localCount + phoneCount;
    el('navDeviceBadge').textContent = String(totalCount);
    el('heroActiveCount').textContent = String(totalCount);
    el('heroActiveSub').textContent = `${localCount} 本机输出 · ${phoneCount} 外部手机`;
    el('stepDevicesVal').textContent = `${totalCount} 台`;
    el('stepDevices').classList.toggle('ok', totalCount > 0);

    const calCache = state.config?.calibration_cache || {};
    const activeIds = [
      ...(state.config.selected_local_outputs || []),
      ...(state.phones || []).map(p => p.client_id),
    ];
    const calDone = activeIds.filter(id => Boolean(calCache[id])).length;
    el('stepCalibVal').textContent = activeIds.length ? `已标定 ${calDone}/${activeIds.length}` : '待标定';
    el('stepCalib').classList.toggle('ok', activeIds.length > 0 && calDone === activeIds.length);

    el('stepSyncVal').textContent = state.broadcasting ? `${state.sync.common_target_ms}ms LIVE` : '待机';
    el('stepSync').classList.toggle('live', state.broadcasting);

    const vbcableInstalled = state.hardware?.vbcable_installed !== false;
    const vbcBanner = el('vbcableBanner');
    if (vbcBanner) {
      if (vbcableInstalled) vbcableDismissed = false;
      vbcBanner.hidden = vbcableInstalled || vbcableDismissed;
    }

    const routeStateEl = el('heroRouteState');
    if (!vbcableInstalled) {
      routeStateEl.textContent = state.broadcasting ? '回环运行中（无虚拟声卡）' : '未安装 VB-CABLE';
      routeStateEl.classList.add('warn-text');
      el('heroRouteSub').textContent = state.route_message || '推荐安装免费 VB-Audio Virtual Cable，避免电脑扬声器与手机出现双重回声';
    } else {
      routeStateEl.textContent = state.route_switched ? 'VB-CABLE 已隔离' : (state.broadcasting ? '回环运行中' : 'VB-CABLE 就绪');
      routeStateEl.classList.remove('warn-text');
      el('heroRouteSub').textContent = state.route_message || state.capture_status || 'VB-CABLE 自动接管与崩溃恢复已就绪';
    }

    const rms = state.capture_rms || 0;
    const pct = Math.min(100, Math.round(rms * 420));
    el('captureMeterFill').style.width = `${pct}%`;
    el('captureDbText').textContent = rms > 0.001 ? `${(20 * Math.log10(rms)).toFixed(0)} dB` : (state.broadcasting ? 'SILENT' : 'IDLE');

    el('autoRouteCheck').checked = Boolean(state.config.auto_route_vbcable);
    el('codecSelect').value = state.config.codec || 'pcm16';
    const routeStatusEl = el('routeStatus');
    if (!vbcableInstalled && !state.route_message) {
      if (routeStatusEl.dataset.mode !== 'missing-vbcable') {
        routeStatusEl.dataset.mode = 'missing-vbcable';
        routeStatusEl.innerHTML = '未检测到 VB-Audio Virtual Cable，当前将使用普通回环捕获。<button type="button" class="inline-action-link" id="inlineVbcableLink">前往官网安装 ↗</button>';
        el('inlineVbcableLink')?.addEventListener('click', openVbcableDownloadPage);
      }
    } else {
      routeStatusEl.dataset.mode = 'normal';
      routeStatusEl.textContent = state.route_message || '';
    }

    if (state.recovered_notice) showNotice(state.recovered_notice, 8000);
    else if (state.capture_error) showNotice(`⚠ ${state.capture_error}`, 0);

    renderHardwareSelects();
    renderSpatialPanel();
    renderLocalOutputsOverview();
    renderPhonesOverview();
    renderOverviewMediaAndMasterVolume();
    renderDeviceManagement();
    renderQr();
    renderCalibration();
    renderTelemetryTable();
  }

  let lastDashMasterSend = 0;
  function renderOverviewMediaAndMasterVolume() {
    if (!state) return;
    const m = state.media || { available: false, title: '', artist: '', album: '', app: '', status: 'idle' };
    const statusMap = { playing: '播放中', paused: '已暂停', stopped: '已停止', idle: '待机', closed: '待机', opened: '就绪', changing: '切歌中' };
    const stText = statusMap[m.status] || '待机';
    const isPlaying = m.status === 'playing';

    const appTag = el('dashMediaApp');
    appTag.textContent = m.app || stText;
    appTag.className = 'tag' + (isPlaying ? ' ok' : '');

    el('dashMediaTitle').textContent = m.title || (m.app ? `${m.app} · ${stText}` : '等待主机播放媒体');
    const subParts = [];
    if (m.artist) subParts.push(m.artist);
    if (m.album && m.album !== m.title) subParts.push(m.album);
    if (m.available) subParts.push(stText);
    el('dashMediaSub').textContent = subParts.length ? subParts.join(' · ') : '支持控制网易云、Spotify、QQ音乐、Chrome 等正在播放的媒体';

    const playSvg = '<svg class="m-ico" viewBox="0 0 12 12" aria-hidden="true"><polygon points="2.5,1.8 10.5,6 2.5,10.2" fill="currentColor"/></svg>';
    const pauseSvg = '<svg class="m-ico" viewBox="0 0 12 12" aria-hidden="true"><rect x="2.2" y="2" width="2.6" height="8" fill="currentColor"/><rect x="7.2" y="2" width="2.6" height="8" fill="currentColor"/></svg>';
    const playBtn = el('dashMediaPlayBtn');
    if (isPlaying) {
      playBtn.innerHTML = `${pauseSvg}<span>暂停</span>`;
      playBtn.className = 'btn dark dash-media-btn';
    } else if (m.status === 'paused') {
      playBtn.innerHTML = `${playSvg}<span>继续播放</span>`;
      playBtn.className = 'btn outline dash-media-btn';
    } else {
      playBtn.innerHTML = `${playSvg}<span>播放 / 暂停</span>`;
      playBtn.className = 'btn dark dash-media-btn';
    }

    const mv = Number.isFinite(state.config?.master_volume) ? state.config.master_volume : 1.0;
    const mm = Boolean(state.config?.master_muted);
    const pct = Math.round(mv * 100);
    if (!draggingControl) {
      el('dashMasterVolSlider').value = String(pct);
    }
    el('dashMasterVolVal').textContent = mm ? 'MUTE' : `${pct}%`;
    const muteBtn = el('dashMasterMuteBtn');
    muteBtn.textContent = mm ? '已静音' : '全局音量';
    muteBtn.className = `btn small ${mm ? 'muted-on' : 'outline'}`;
  }

  // Global Actions
  el('broadcastBtn').addEventListener('click', async () => {
    if (state?.broadcasting) await postJson('/api/broadcast/stop');
    else await postJson('/api/broadcast/start');
  });

  // Playback Mode & Spatial Controls
  el('modeWholeHomeBtn').addEventListener('click', () => postJson('/api/spatial/mode', { mode: 'whole_home' }));
  el('modeMultiStereoBtn').addEventListener('click', () => postJson('/api/spatial/mode', { mode: 'multi_stereo' }));
  document.querySelectorAll('.preset-btn').forEach(btn => {
    btn.addEventListener('click', () => postJson('/api/spatial/preset', { preset: btn.dataset.preset }));
  });
  el('swapLrBtn').addEventListener('click', () => postJson('/api/spatial/swap-lr'));

  const crossoverSlider = el('crossoverSlider');
  crossoverSlider.addEventListener('pointerdown', () => { draggingControl = true; });
  crossoverSlider.addEventListener('input', () => {
    el('crossoverVal').textContent = `${crossoverSlider.value} Hz`;
  });
  crossoverSlider.addEventListener('change', async () => {
    draggingControl = false;
    await postJson('/api/spatial/crossover', { crossover_hz: Number(crossoverSlider.value) });
  });
  el('satHpfCheck').addEventListener('change', async (e) => {
    await postJson('/api/spatial/crossover', { satellite_hpf: e.target.checked });
  });

  document.querySelectorAll('.spatial-loop-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      const curType = state?.spatial?.testing_type;
      if (curType === btn.dataset.test) {
        const res = await postJson('/api/spatial/test/stop');
        if (res.message) showNotice(res.message, 2500);
        return;
      }
      const res = await postJson('/api/spatial/test', { test_type: btn.dataset.test });
      if (res.message) showNotice(res.message, 5500);
    });
  });

  el('stopSpatialTestBtn').addEventListener('click', async () => {
    const res = await postJson('/api/spatial/test/stop');
    if (res.message) showNotice(res.message, 2500);
  });

  el('resetLoudnessBtn').addEventListener('click', async () => {
    await postJson('/api/spatial/loudness/reset');
    showNotice('所有设备的声道响度校准已归零 (0.0 dB)', 2500);
  });

  document.querySelectorAll('.spatial-test-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      const allBtns = Array.from(document.querySelectorAll('.spatial-test-btn'));
      const origText = btn.textContent;
      allBtns.forEach(b => { b.disabled = true; });
      btn.textContent = '播放测试中…';
      try {
        const res = await postJson('/api/spatial/test', { test_type: btn.dataset.test });
        if (res.message) showNotice(res.message, 4000);
      } catch (err) {
        showNotice(`声道测试失败：${err.message || err}`, 4000);
      } finally {
        btn.textContent = origText;
        allBtns.forEach(b => { b.disabled = false; });
      }
    });
  });

  el('dashMediaPrevBtn').addEventListener('click', () => postJson('/api/media-control', { action: 'prev' }));
  el('dashMediaPlayBtn').addEventListener('click', () => postJson('/api/media-control', { action: 'play_pause' }));
  el('dashMediaNextBtn').addEventListener('click', () => postJson('/api/media-control', { action: 'next' }));

  el('dashMasterMuteBtn').addEventListener('click', async () => {
    const mv = Number.isFinite(state?.config?.master_volume) ? state.config.master_volume : 1.0;
    const nextMuted = !Boolean(state?.config?.master_muted);
    await postJson('/api/master-volume', { volume: mv, muted: nextMuted });
  });

  const dashMasterSlider = el('dashMasterVolSlider');
  dashMasterSlider.addEventListener('pointerdown', () => { draggingControl = true; });
  dashMasterSlider.addEventListener('input', () => {
    const val = Number(dashMasterSlider.value);
    el('dashMasterVolVal').textContent = `${val}%`;
    const now = performance.now();
    if (now - lastDashMasterSend >= 50) {
      lastDashMasterSend = now;
      postJson('/api/master-volume', { volume: val / 100, muted: false });
    }
  });
  dashMasterSlider.addEventListener('change', async () => {
    draggingControl = false;
    const val = Number(dashMasterSlider.value);
    await postJson('/api/master-volume', { volume: val / 100, muted: false });
  });

  el('quickCalibBtn').addEventListener('click', () => {
    switchTab('calibrate');
    if (!state?.calibration?.running) triggerCalibration(null);
  });

  el('refreshBtn').addEventListener('click', async () => {
    lastHwKey = ''; lastLocalKey = ''; lastManageLocalKey = ''; lastCalibCardsKey = '';
    state = await postJson('/api/refresh');
    renderAll();
    showNotice('已重新扫描 Windows 音频设备与局域网网卡', 2500);
  });

  el('copyUrlBtn').addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(el('joinUrlInput').value);
      el('copyUrlBtn').textContent = '已复制 ✓';
      setTimeout(() => { el('copyUrlBtn').textContent = '复制链接'; }, 1500);
    } catch {}
  });

  el('unmuteAllBtn').addEventListener('click', async () => {
    if (!state) return;
    for (const p of state.phones || []) {
      if (p.muted) await postJson('/api/phone-volume', { device_id: p.client_id, volume: p.volume ?? 1.0, muted: false });
    }
    for (const id of state.config.selected_local_outputs || []) {
      if (state.config.local_muted?.[id]) await postJson('/api/local-volume', { device_id: id, volume: state.config.local_volumes?.[id] ?? 1.0, muted: false });
    }
    showNotice('已取消所有设备静音', 2500);
  });

  el('resetVolAllBtn').addEventListener('click', async () => {
    if (!state) return;
    for (const p of state.phones || []) {
      await postJson('/api/phone-volume', { device_id: p.client_id, volume: 1.0, muted: false });
    }
    for (const id of state.config.selected_local_outputs || []) {
      await postJson('/api/local-volume', { device_id: id, volume: 1.0, muted: false });
    }
    showNotice('所有设备音量已重置为 100%', 2500);
  });

  el('captureSelect').addEventListener('change', async (e) => {
    await postJson('/api/settings', { preferred_capture_device: e.target.value });
  });
  el('autoRouteCheck').addEventListener('change', async (e) => {
    await postJson('/api/settings', { auto_route_vbcable: e.target.checked });
  });
  el('lanSelect').addEventListener('change', async (e) => {
    await postJson('/api/settings', { selected_lan_ip: e.target.value });
  });
  el('codecSelect').addEventListener('change', async (e) => {
    await postJson('/api/settings', { codec: e.target.value });
  });
  el('marginSlider').addEventListener('change', async (e) => {
    await postJson('/api/settings', { safety_margin_ms: Number(e.target.value) });
  });
  el('micModeSelect').addEventListener('change', () => {
    lastHwKey = '';
    renderHardwareSelects();
  });

  el('startCalibBtn').addEventListener('click', () => triggerCalibration(null));
  el('calibSelectedBtn').addEventListener('click', () => {
    const ids = [...calibSelection];
    if (!ids.length) {
      showNotice('请先在下方勾选需要校准的设备卡片，或直接点「全部设备一键对齐」', 4000);
      return;
    }
    triggerCalibration(ids);
  });
  el('cancelCalibBtn').addEventListener('click', async () => {
    await postJson('/api/calibrate/cancel');
  });

  el('verifyClicksBtn').addEventListener('click', async () => {
    el('verifyClicksBtn').disabled = true;
    el('verifyClicksBtn').textContent = '播放验证拍中…';
    try {
      const res = await postJson('/api/calibrate/verify-clicks');
      if (res.message) showNotice(res.message, 5000);
    } finally {
      el('verifyClicksBtn').disabled = false;
      el('verifyClicksBtn').textContent = '试听同步验证拍';
    }
  });

  el('viewLogsBtn').addEventListener('click', async () => {
    const res = await fetch('/api/logs?lines=250');
    const data = await res.json();
    el('diagPreview').textContent = `# ${data.app_log}\n# Telemetry: ${data.telemetry_log}\n\n${data.content}`;
  });

  el('viewDiagBtn').addEventListener('click', async () => {
    const res = await fetch('/api/diagnostics');
    const data = await res.json();
    el('diagPreview').textContent = JSON.stringify(data, null, 2);
  });

  el('openLogsDirBtn').addEventListener('click', async () => {
    const res = await postJson('/api/logs/open-folder');
    if (res.ok) showNotice(`已打开日志目录：${res.path}`, 3500);
    else showNotice(`日志路径：${res.path}`, 5000);
  });

  el('saveLogBtn').addEventListener('click', async () => {
    const btn = el('saveLogBtn');
    btn.disabled = true;
    btn.textContent = '等待另存为…';
    try {
      const res = await postJson('/api/logs/save-as');
      if (res.ok) {
        showNotice(`日志已保存至：${res.path}`, 5000);
      } else if (res.use_browser_download) {
        window.location.href = '/api/logs/download';
        showNotice('已触发浏览器下载本次完整日志报告', 4000);
      } else if (!res.cancelled) {
        showNotice(`保存日志失败：${res.message || '未知错误'}`, 5000);
      }
    } catch (err) {
      showNotice(`保存日志失败：${err.message || err}`, 5000);
    } finally {
      btn.disabled = false;
      btn.textContent = '保存日志…';
    }
  });

  el('openVbcableBtn')?.addEventListener('click', openVbcableDownloadPage);
  el('recheckVbcableBtn')?.addEventListener('click', async () => {
    const btn = el('recheckVbcableBtn');
    btn.disabled = true;
    btn.textContent = '检测中…';
    try {
      const nextState = await postJson('/api/refresh');
      state = nextState;
      lastHwKey = '';
      renderAll();
      if (state.hardware?.vbcable_installed) {
        showNotice('✓ 已检测到 VB-Audio Virtual Cable，音频路由隔离已就绪！', 5000);
      } else {
        showNotice('仍未检测到 VB-Audio Virtual Cable。若刚安装完成，请重启 Windows 音频服务或重新打开本软件后再试。', 6500);
      }
    } finally {
      btn.disabled = false;
      btn.textContent = '已安装 · 重新检测';
    }
  });
  el('dismissVbcableBtn')?.addEventListener('click', () => {
    vbcableDismissed = true;
    if (el('vbcableBanner')) el('vbcableBanner').hidden = true;
  });

  function connectDashboardWs() {
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(`${proto}//${location.host}/ws/dashboard`);
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.type === 'state') {
        state = msg.data;
        renderAll();
      }
    };
    ws.onclose = () => setTimeout(connectDashboardWs, 1500);
  }

  connectDashboardWs();
})();
