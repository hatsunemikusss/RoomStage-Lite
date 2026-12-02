import React from 'react';
import { COLORS, FONTS } from '../theme';
import { SwissBrandMark } from './SwissPrimitives';

export interface LiveDesktopProps {
  /** Checked local devices */
  pcChecked?: boolean;
  btChecked?: boolean;
  /** Connected phones count (0..3) */
  phonesConnected?: number;
  /** Broadcasting LIVE state */
  broadcasting?: boolean;
  /** Calibration finished badge */
  calibrated?: boolean;
  /** Playback mode */
  spatialMode?: 'whole_home' | 'multi_stereo';
  /** Active preset key */
  spatialPreset?: 'stereo_2_0' | 'sub_2_1' | 'cinema_5_1';
  /** Per-device role labels in multi_stereo mode */
  roles?: {
    pc: string;
    bt: string;
    phone1: string;
    phone2: string;
    phone3: string;
  };
  /** Animated pink noise testing channel */
  testingChannel?: 'L' | 'R' | 'SUB' | null;
  /** Loudness dB value for phone1 slider */
  phone1Db?: number;
  /** Animated QR laser sweep progress 0..1 */
  qrScanProgress?: number;
  /** Audio activity beat 0..1 */
  beat?: number;
  /** Master volume 0..100 */
  masterVolume?: number;
  /** Now playing song */
  trackTitle?: string;
  trackArtist?: string;
  /** Optional cursor rendered inside the 1280x780 coordinate space */
  cursor?: React.ReactNode;
}

const DEFAULT_ROLES = {
  pc: 'SUB · 低音',
  bt: 'C · 中置',
  phone1: 'L · 左声道',
  phone2: 'R · 右声道',
  phone3: 'SL · 左环绕',
};

/** Deterministic crisp Swiss QR matrix (pure SVG, zero blur at any zoom!) */
const CrispQrSvg: React.FC<{ scanProgress?: number }> = ({ scanProgress = 0 }) => {
  const N = 21;
  const cells: React.ReactNode[] = [];
  const isFinder = (r: number, c: number) =>
    (r < 7 && c < 7) || (r < 7 && c >= N - 7) || (r >= N - 7 && c < 7);
  for (let r = 0; r < N; r++) {
    for (let c = 0; c < N; c++) {
      let on = false;
      if (isFinder(r, c)) {
        const lr = r >= N - 7 ? r - (N - 7) : r;
        const lc = c >= N - 7 ? c - (N - 7) : c;
        on = lr === 0 || lr === 6 || lc === 0 || lc === 6 || (lr >= 2 && lr <= 4 && lc >= 2 && lc <= 4);
      } else {
        on = ((r * 37 + c * 17 + r * c * 13) % 11) < 5;
      }
      if (on) {
        cells.push(<rect key={`${r}-${c}`} x={c * 5 + 4} y={r * 5 + 4} width="5" height="5" fill={COLORS.ink} />);
      }
    }
  }
  return (
    <div style={{ position: 'relative', width: 114, height: 114, border: `1.5px solid ${COLORS.ink}`, background: '#fff', flexShrink: 0 }}>
      <svg viewBox="0 0 113 113" width="114" height="114">
        {cells}
      </svg>
      {scanProgress > 0 && scanProgress < 1 && (
        <div
          style={{
            position: 'absolute',
            left: 2,
            right: 2,
            top: `${scanProgress * 92}%`,
            height: 4,
            backgroundColor: COLORS.vermilion,
            boxShadow: `0 0 14px ${COLORS.vermilion}`,
          }}
        />
      )}
    </div>
  );
};

export const LiveDesktopUI: React.FC<LiveDesktopProps> = ({
  pcChecked = true,
  btChecked = true,
  phonesConnected = 2,
  broadcasting = true,
  calibrated = true,
  spatialMode = 'whole_home',
  spatialPreset = 'sub_2_1',
  roles = DEFAULT_ROLES,
  testingChannel = null,
  phone1Db = 0.0,
  qrScanProgress = 0,
  beat = 0.4,
  masterVolume = 85,
  trackTitle = '夜曲 (Nocturne)',
  trackArtist = '网易云音乐 · 播放中',
  cursor,
}) => {
  const activeCount = (pcChecked ? 1 : 0) + (btChecked ? 1 : 0) + phonesConnected;
  const targetMs = calibrated ? '248.6' : '180.0';
  const isSpatial = spatialMode === 'multi_stereo';

  const phonesList = [
    { name: 'iPhone 16 Pro', ip: '172.20.10.1', role: roles.phone1, err: '+0.8ms', active: phonesConnected >= 1 },
    { name: '小米 15 Ultra', ip: '172.20.10.2', role: roles.phone2, err: '+1.1ms', active: phonesConnected >= 2 },
    { name: 'iPad Air', ip: '172.20.10.3', role: roles.phone3, err: '+0.6ms', active: phonesConnected >= 3 },
  ].filter((p) => p.active);

  const stageBoxes = [
    { id: 'L', title: 'L · 左声道', sub: 'iPhone 16 Pro', x: 8, y: 8, active: isSpatial, hot: testingChannel === 'L' },
    { id: 'C', title: 'C · 中置', sub: spatialPreset === 'cinema_5_1' ? '小爱蓝牙音箱' : '空闲', x: 118, y: 8, active: isSpatial && spatialPreset === 'cinema_5_1', hot: false },
    { id: 'R', title: 'R · 右声道', sub: '小米 15 Ultra', x: 228, y: 8, active: isSpatial, hot: testingChannel === 'R' },
    { id: 'SUB', title: 'SUB ≤120Hz', sub: spatialPreset !== 'stereo_2_0' ? 'PC 扬声器' : '空闲', x: 118, y: 58, active: isSpatial && spatialPreset !== 'stereo_2_0', hot: testingChannel === 'SUB' },
    { id: 'SL', title: 'SL · 左环绕', sub: spatialPreset === 'cinema_5_1' ? 'iPad Air' : '空闲', x: 8, y: 108, active: isSpatial && spatialPreset === 'cinema_5_1', hot: false },
    { id: 'SR', title: 'SR · 右环绕', sub: spatialPreset === 'cinema_5_1' ? '卧室音箱' : '空闲', x: 228, y: 108, active: isSpatial && spatialPreset === 'cinema_5_1', hot: false },
  ];

  return (
    <div
      style={{
        position: 'relative',
        width: 1280,
        height: 780,
        backgroundColor: COLORS.paper,
        border: `2px solid ${COLORS.ink}`,
        boxShadow: '0 32px 84px rgba(17,17,17,0.22)',
        display: 'grid',
        gridTemplateColumns: '196px 1fr',
        fontFamily: FONTS.sans,
        color: COLORS.ink,
        overflow: 'hidden',
      }}
    >
      {/* Left Architectural Sidebar */}
      <div
        style={{
          backgroundColor: COLORS.surface,
          borderRight: `1.5px solid ${COLORS.ink}`,
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          padding: '16px 0',
        }}
      >
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '0 16px 16px', borderBottom: `1px solid ${COLORS.rule}` }}>
            <SwissBrandMark size={30} pulse={broadcasting ? beat : 0} />
            <div>
              <div style={{ fontFamily: FONTS.mono, fontSize: 12, fontWeight: 900, letterSpacing: '0.06em' }}>ROOMSTAGE</div>
              <div style={{ fontSize: 10, color: COLORS.ink3 }}>全屋声场青春版 · v1.0</div>
            </div>
          </div>

          <div style={{ marginTop: 10 }}>
            {[
              { num: '01', label: '总览控制台', active: true },
              { num: '02', label: '已连接设备', badge: activeCount },
              { num: '03', label: '声学对齐' },
              { num: '04', label: '网络校验' },
              { num: '05', label: '系统设置' },
            ].map((item) => (
              <div
                key={item.num}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  padding: '10px 16px',
                  fontSize: 13,
                  fontWeight: item.active ? 700 : 500,
                  backgroundColor: item.active ? COLORS.paper : 'transparent',
                  borderLeft: item.active ? `4px solid ${COLORS.vermilion}` : '4px solid transparent',
                  color: item.active ? COLORS.ink : COLORS.ink2,
                }}
              >
                <span style={{ fontFamily: FONTS.mono, fontSize: 11, color: item.active ? COLORS.vermilion : COLORS.ink3 }}>{item.num}</span>
                <span>{item.label}</span>
                {item.badge !== undefined && (
                  <span style={{ marginLeft: 'auto', fontFamily: FONTS.mono, fontSize: 11, padding: '1px 6px', border: `1px solid ${COLORS.rule}` }}>
                    {item.badge}
                  </span>
                )}
              </div>
            ))}
          </div>
        </div>

        {/* Bottom sidebar readouts */}
        <div style={{ padding: '14px 16px 0', borderTop: `1px solid ${COLORS.rule}`, display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div>
            <div style={{ fontFamily: FONTS.mono, fontSize: 9.5, color: COLORS.ink3 }}>COMMON TARGET</div>
            <div style={{ fontFamily: FONTS.mono, fontSize: 22, fontWeight: 800 }}>
              {targetMs} <span style={{ fontSize: 11, color: COLORS.ink3 }}>ms</span>
            </div>
          </div>
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontFamily: FONTS.mono, fontSize: 9.5, color: COLORS.ink3 }}>
              <span>INPUT LEVEL</span>
              <span>{broadcasting ? `-${Math.round(18 - beat * 8)} dB` : 'IDLE'}</span>
            </div>
            <div style={{ height: 6, background: COLORS.surfaceAlt, border: `1px solid ${COLORS.rule}`, marginTop: 4 }}>
              <div style={{ width: `${broadcasting ? 42 + beat * 46 : 0}%`, height: '100%', background: COLORS.ink }} />
            </div>
          </div>
        </div>
      </div>

      {/* Main Workspace */}
      <div style={{ display: 'flex', flexDirection: 'column', minWidth: 0 }}>
        {/* Topbar */}
        <div
          style={{
            backgroundColor: COLORS.surface,
            borderBottom: `1.5px solid ${COLORS.ink}`,
            padding: '10px 20px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 12 }}>
            <span>
              ① 设备接入 · <strong style={{ color: COLORS.ok, fontFamily: FONTS.mono }}>{activeCount} 台</strong>
            </span>
            <span style={{ color: COLORS.rule }}>/</span>
            <span>
              ② 声学对齐 ·{' '}
              <strong style={{ color: calibrated ? COLORS.ok : COLORS.ink, fontFamily: FONTS.mono }}>
                {calibrated ? `已标定 ${activeCount}/${activeCount}` : '待标定'}
              </strong>
            </span>
            <span style={{ color: COLORS.rule }}>/</span>
            <span>
              ③ 同步播放 ·{' '}
              <strong style={{ color: broadcasting ? COLORS.vermilion : COLORS.ink, fontFamily: FONTS.mono }}>
                {broadcasting ? `${targetMs}ms LIVE` : '待机'}
              </strong>
            </span>
          </div>

          <div style={{ display: 'flex', gap: 8 }}>
            <div style={{ padding: '6px 12px', border: `1.5px solid ${COLORS.ink}`, fontSize: 12, fontWeight: 700, background: COLORS.surface }}>
              一键声学对齐
            </div>
            <div
              style={{
                padding: '6px 14px',
                border: `1.5px solid ${broadcasting ? COLORS.ink : COLORS.vermilion}`,
                backgroundColor: broadcasting ? COLORS.ink : COLORS.vermilion,
                color: '#fff',
                fontSize: 12,
                fontWeight: 700,
              }}
            >
              {broadcasting ? '■ 停止同步播放' : '开始同步播放'}
            </div>
          </div>
        </div>

        {/* Content body */}
        <div style={{ padding: '14px 18px', display: 'flex', flexDirection: 'column', gap: 12, flex: 1 }}>
          {/* 3 Hero KPI cells */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', border: `1.5px solid ${COLORS.ink}`, background: COLORS.surface }}>
            <div style={{ padding: '10px 14px', borderRight: `1px solid ${COLORS.rule}` }}>
              <div style={{ fontFamily: FONTS.mono, fontSize: 9.5, color: COLORS.ink3 }}>01 · 全屋对齐目标</div>
              <div style={{ fontFamily: FONTS.mono, fontSize: 28, fontWeight: 800, marginTop: 2 }}>
                {targetMs} <span style={{ fontSize: 12, color: COLORS.ink3 }}>ms</span>
              </div>
            </div>
            <div style={{ padding: '10px 14px', borderRight: `1px solid ${COLORS.rule}` }}>
              <div style={{ fontFamily: FONTS.mono, fontSize: 9.5, color: COLORS.ink3 }}>02 · 同步设备数</div>
              <div style={{ fontFamily: FONTS.mono, fontSize: 28, fontWeight: 800, marginTop: 2 }}>
                {activeCount} <span style={{ fontSize: 12, color: COLORS.ink3 }}>台在线</span>
              </div>
            </div>
            <div style={{ padding: '10px 14px' }}>
              <div style={{ fontFamily: FONTS.mono, fontSize: 9.5, color: COLORS.ink3 }}>03 · 音频路由隔离</div>
              <div style={{ fontSize: 20, fontWeight: 800, marginTop: 5, color: COLORS.ok }}>VB-CABLE 已隔离</div>
            </div>
          </div>

          {/* Playback Mode Bar (Expands dynamically when spatialMode === 'multi_stereo'!) */}
          <div style={{ border: `1.5px solid ${COLORS.ink}`, background: COLORS.surface, padding: '10px 14px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <span style={{ fontFamily: FONTS.mono, fontSize: 10, color: COLORS.ink3, fontWeight: 700 }}>PLAYBACK MODE</span>
                <strong style={{ fontSize: 15 }}>{isSpatial ? '多设备立体声模式' : '全屋音响模式'}</strong>
                <span
                  style={{
                    fontFamily: FONTS.mono,
                    fontSize: 10.5,
                    padding: '2px 8px',
                    border: `1px solid ${isSpatial ? COLORS.ok : COLORS.rule}`,
                    color: isSpatial ? COLORS.ok : COLORS.ink2,
                    backgroundColor: isSpatial ? COLORS.okSoft : COLORS.paper,
                  }}
                >
                  {isSpatial ? (spatialPreset === 'stereo_2_0' ? '2.0 左右声道' : spatialPreset === 'sub_2_1' ? '2.1 重低音' : '5.1 影院') : '所有设备播放完整立体声'}
                </span>
              </div>
              <div style={{ display: 'flex', gap: 6 }}>
                <div
                  style={{
                    padding: '5px 11px',
                    fontFamily: FONTS.mono,
                    fontSize: 11,
                    fontWeight: 700,
                    background: !isSpatial ? COLORS.ink : COLORS.surface,
                    color: !isSpatial ? '#fff' : COLORS.ink,
                    border: `1.5px solid ${COLORS.ink}`,
                  }}
                >
                  全屋音响模式 · ALL FULL
                </div>
                <div
                  style={{
                    padding: '5px 11px',
                    fontFamily: FONTS.mono,
                    fontSize: 11,
                    fontWeight: 700,
                    background: isSpatial ? COLORS.vermilion : COLORS.surface,
                    color: isSpatial ? '#fff' : COLORS.ink,
                    border: `1.5px solid ${isSpatial ? COLORS.vermilion : COLORS.ink}`,
                  }}
                >
                  多设备立体声 · SPATIAL
                </div>
              </div>
            </div>

            {isSpatial && (
              <div style={{ marginTop: 10, paddingTop: 10, borderTop: `1px solid ${COLORS.rule}`, display: 'grid', gridTemplateColumns: '1.25fr 1fr', gap: 14 }}>
                {/* Left controls */}
                <div style={{ display: 'flex', flexDirection: 'column', gap: 9 }}>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    {[
                      { k: 'stereo_2_0', t: '2.0 左右声道' },
                      { k: 'sub_2_1', t: '2.1 重低音' },
                      { k: 'cinema_5_1', t: '5.1 影院' },
                    ].map((p) => (
                      <span
                        key={p.k}
                        style={{
                          padding: '4px 10px',
                          fontSize: 11,
                          fontWeight: 700,
                          border: `1.5px solid ${spatialPreset === p.k ? COLORS.vermilion : COLORS.ink}`,
                          background: spatialPreset === p.k ? COLORS.vermilion : COLORS.surface,
                          color: spatialPreset === p.k ? '#fff' : COLORS.ink,
                        }}
                      >
                        {p.t}
                      </span>
                    ))}
                    <span style={{ padding: '4px 10px', fontSize: 11, fontWeight: 700, background: COLORS.ink, color: '#fff' }}>左右互换 L↔R</span>
                  </div>

                  {/* Pink noise test & dB balance slider */}
                  <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                    <span
                      style={{
                        padding: '4px 10px',
                        fontSize: 11,
                        fontWeight: 700,
                        background: testingChannel === 'L' || testingChannel === 'R' ? COLORS.vermilion : COLORS.ink,
                        color: '#fff',
                      }}
                    >
                      {testingChannel === 'L' ? '● 粉红噪声 → 左 L' : testingChannel === 'R' ? '● 粉红噪声 → 右 R' : '左↔右交替校响'}
                    </span>
                    <span
                      style={{
                        padding: '4px 10px',
                        fontSize: 11,
                        fontWeight: 700,
                        background: testingChannel === 'SUB' ? COLORS.vermilion : COLORS.surface,
                        color: testingChannel === 'SUB' ? '#fff' : COLORS.ink,
                        border: `1px solid ${COLORS.ink}`,
                      }}
                    >
                      低音↔主箱校响
                    </span>
                    <span style={{ fontFamily: FONTS.mono, fontSize: 11, color: COLORS.ink3, marginLeft: 'auto' }}>分频 120 Hz</span>
                  </div>

                  {/* Real dB slider */}
                  <div style={{ background: COLORS.paper, border: `1px solid ${COLORS.rule}`, padding: '7px 10px', display: 'flex', alignItems: 'center', gap: 10 }}>
                    <span style={{ fontFamily: FONTS.mono, fontSize: 10.5, fontWeight: 700, padding: '1px 6px', background: COLORS.ink, color: '#fff' }}>L</span>
                    <span style={{ fontSize: 12, fontWeight: 700, minWidth: 92 }}>iPhone 16 Pro</span>
                    <div style={{ flex: 1, height: 4, background: COLORS.rule, position: 'relative' }}>
                      <div
                        style={{
                          position: 'absolute',
                          left: `${((phone1Db + 12) / 18) * 100}%`,
                          top: -6,
                          width: 10,
                          height: 16,
                          background: COLORS.vermilion,
                        }}
                      />
                    </div>
                    <span style={{ fontFamily: FONTS.mono, fontSize: 12, fontWeight: 800, minWidth: 56, textAlign: 'right' }}>
                      {phone1Db >= 0 ? '+' : ''}
                      {phone1Db.toFixed(1)} dB
                    </span>
                  </div>
                </div>

                {/* Right 2D Soundstage SVG */}
                <svg viewBox="0 0 338 158" style={{ width: '100%', height: 126, background: COLORS.paper, border: `1px solid ${COLORS.rule}` }}>
                  {stageBoxes.map((b) => (
                    <g key={b.id}>
                      <rect
                        x={b.x}
                        y={b.y}
                        width="102"
                        height="40"
                        fill={b.hot ? COLORS.vermilion : b.active ? COLORS.ink : '#fff'}
                        stroke={b.hot ? COLORS.vermilion : b.active ? COLORS.ink : COLORS.rule}
                        strokeWidth={b.hot ? 2.5 : 1}
                      />
                      <text x={b.x + 51} y={b.y + 17} textAnchor="middle" fontFamily={FONTS.mono} fontSize="9.5" fontWeight="700" fill={b.hot || b.active ? '#fff' : COLORS.ink3}>
                        {b.title}
                      </text>
                      <text x={b.x + 51} y={b.y + 32} textAnchor="middle" fontFamily={FONTS.sans} fontSize="9.5" fill={b.hot || b.active ? '#f5f4f0' : COLORS.ink3}>
                        {b.hot ? '● 发声中' : b.sub}
                      </text>
                    </g>
                  ))}
                  <circle cx="169" cy="126" r="10" fill="#fff" stroke={COLORS.ink} strokeWidth="1.5" />
                  <circle cx="169" cy="126" r="3" fill={COLORS.vermilion} />
                </svg>
              </div>
            )}
          </div>

          {/* Bottom Split: Left Devices List | Right QR + Now Playing */}
          <div style={{ display: 'grid', gridTemplateColumns: '1.22fr 1fr', gap: 14, flex: 1, minHeight: 0 }}>
            {/* Left Devices Panel */}
            <div style={{ border: `1.5px solid ${COLORS.ink}`, background: COLORS.surface, padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div style={{ fontSize: 13, fontWeight: 800 }}>当前参与同步的设备</div>

              {[
                { name: '扬声器 (Realtek Audio)', checked: pcChecked, role: roles.pc, tag: calibrated ? '已对齐 · 5ms' : '待对齐' },
                { name: '小爱蓝牙音箱 Pro', checked: btChecked, role: roles.bt, tag: calibrated ? '已对齐 · 189ms' : '待对齐' },
              ].map((dev) => (
                <div
                  key={dev.name}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 10,
                    padding: '8px 10px',
                    border: `1px solid ${dev.checked ? COLORS.ink : COLORS.rule}`,
                    backgroundColor: dev.checked ? COLORS.paper : COLORS.surface,
                  }}
                >
                  <div
                    style={{
                      width: 16,
                      height: 16,
                      border: `1.5px solid ${COLORS.ink}`,
                      backgroundColor: dev.checked ? COLORS.ink : '#fff',
                      color: '#fff',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      fontSize: 11,
                      fontWeight: 900,
                    }}
                  >
                    {dev.checked ? '✓' : ''}
                  </div>
                  <span style={{ fontSize: 12.5, fontWeight: 700, flex: 1 }}>{dev.name}</span>
                  {isSpatial && dev.checked && (
                    <span style={{ fontFamily: FONTS.mono, fontSize: 10.5, padding: '2px 7px', background: COLORS.ink, color: '#fff', fontWeight: 700 }}>
                      {dev.role}
                    </span>
                  )}
                  <span
                    style={{
                      fontFamily: FONTS.mono,
                      fontSize: 10.5,
                      padding: '2px 7px',
                      border: `1px solid ${calibrated && dev.checked ? COLORS.ok : COLORS.rule}`,
                      color: calibrated && dev.checked ? COLORS.ok : COLORS.ink3,
                      background: calibrated && dev.checked ? COLORS.okSoft : '#fff',
                    }}
                  >
                    {dev.tag}
                  </span>
                </div>
              ))}

              <div style={{ fontSize: 11.5, fontWeight: 700, color: COLORS.ink3, marginTop: 4 }}>
                已接入手机 ({phonesList.length})
              </div>
              {phonesList.map((ph) => (
                <div
                  key={ph.name}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 10,
                    padding: '8px 10px',
                    border: `1px solid ${COLORS.ink}`,
                    backgroundColor: COLORS.paper,
                  }}
                >
                  <div style={{ width: 8, height: 8, borderRadius: '50%', background: COLORS.ok }} />
                  <div style={{ flex: 1 }}>
                    <div style={{ fontSize: 12.5, fontWeight: 700 }}>{ph.name}</div>
                    <div style={{ fontFamily: FONTS.mono, fontSize: 10, color: COLORS.ok }}>
                      {calibrated ? `已锁定 · 误差 ${ph.err}` : '已扫码连入 · 等待对齐'}
                    </div>
                  </div>
                  {isSpatial && (
                    <span style={{ fontFamily: FONTS.mono, fontSize: 10.5, padding: '2px 7px', background: COLORS.ink, color: '#fff', fontWeight: 700 }}>
                      {ph.role}
                    </span>
                  )}
                  {/* Mini live audio equalizer */}
                  <div style={{ display: 'flex', alignItems: 'flex-end', gap: 2, height: 16 }}>
                    {[0.6, 1.0, 0.75].map((m, idx) => (
                      <div
                        key={idx}
                        style={{
                          width: 3,
                          height: `${broadcasting ? Math.max(25, Math.round(beat * 100 * m)) : 20}%`,
                          backgroundColor: COLORS.vermilion,
                        }}
                      />
                    ))}
                  </div>
                </div>
              ))}
            </div>

            {/* Right Stack: QR Join + Now Playing */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div style={{ border: `1.5px solid ${COLORS.ink}`, background: COLORS.surface, padding: '12px 14px', display: 'flex', gap: 12, alignItems: 'center' }}>
                <CrispQrSvg scanProgress={qrScanProgress} />
                <div style={{ flex: 1 }}>
                  <div style={{ fontFamily: FONTS.mono, fontSize: 9.5, color: COLORS.ink3, fontWeight: 700 }}>B · MOBILE JOIN</div>
                  <div style={{ fontSize: 15, fontWeight: 800, marginTop: 2 }}>手机扫码免装接入</div>
                  <div style={{ fontSize: 11.5, color: COLORS.ink2, lineHeight: 1.45, marginTop: 5 }}>
                    无需下载 App，iPhone / Android 浏览器扫码即刻变身无线同步音箱。
                  </div>
                </div>
              </div>

              <div style={{ border: `1.5px solid ${COLORS.ink}`, background: COLORS.surface, padding: '12px 14px', flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <div>
                    <div style={{ fontFamily: FONTS.mono, fontSize: 9.5, color: COLORS.ink3, fontWeight: 700 }}>C · NOW PLAYING</div>
                    <div style={{ fontSize: 14, fontWeight: 800, marginTop: 2 }}>{trackTitle}</div>
                    <div style={{ fontSize: 11, color: COLORS.ink3 }}>{trackArtist}</div>
                  </div>
                  <span style={{ fontFamily: FONTS.mono, fontSize: 10.5, padding: '2px 7px', border: `1px solid ${COLORS.ok}`, color: COLORS.ok, background: COLORS.okSoft }}>
                    PLAYING
                  </span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 8 }}>
                  <span style={{ fontSize: 11, fontWeight: 700, padding: '2px 8px', border: `1px solid ${COLORS.ink}` }}>全局音量</span>
                  <div style={{ flex: 1, height: 4, background: COLORS.rule, position: 'relative' }}>
                    <div style={{ position: 'absolute', left: `${masterVolume}%`, top: -5, width: 8, height: 14, background: COLORS.ink }} />
                  </div>
                  <span style={{ fontFamily: FONTS.mono, fontSize: 12, fontWeight: 800 }}>{masterVolume}%</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Optional live interactive cursor */}
      {cursor}
    </div>
  );
};
