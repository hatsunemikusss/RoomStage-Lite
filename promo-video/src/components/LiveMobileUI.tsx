import React from 'react';
import { COLORS, FONTS } from '../theme';
import { SwissBrandMark } from './SwissPrimitives';

export interface LiveMobileProps {
  deviceName?: string;
  roleBadge?: string;
  trackTitle?: string;
  trackArtist?: string;
  masterVolume?: number;
  beat?: number;
  lockedScreenProgress?: number; // 0 = open browser UI, 1 = iOS lock screen still playing!
  errorMs?: string;
  cursor?: React.ReactNode;
}

export const LiveMobileUI: React.FC<LiveMobileProps> = ({
  deviceName = 'iPhone 16 Pro',
  roleBadge = 'L · 左声道',
  trackTitle = '夜曲 (Nocturne)',
  trackArtist = '网易云音乐 · 播放中',
  masterVolume = 85,
  beat = 0.5,
  lockedScreenProgress = 0,
  errorMs = '+0.6 ms',
  cursor,
}) => {
  return (
    <div
      style={{
        position: 'relative',
        width: 390,
        height: 760,
        backgroundColor: COLORS.ink,
        padding: 13,
        boxShadow: '0 34px 86px rgba(17,17,17,0.28)',
        border: `2px solid ${COLORS.ink}`,
        fontFamily: FONTS.sans,
      }}
    >
      {/* Top status bar */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          padding: '2px 8px 10px',
          fontFamily: FONTS.mono,
          fontSize: 11,
          color: 'rgba(255,255,255,0.72)',
        }}
      >
        <span>13:20 · HTTPS</span>
        <span style={{ color: '#4ade80' }}>● WORKLET LOCKED</span>
      </div>

      {/* Screen inner container */}
      <div
        style={{
          position: 'relative',
          width: '100%',
          height: 704,
          backgroundColor: COLORS.paper,
          padding: 14,
          display: 'flex',
          flexDirection: 'column',
          gap: 12,
          overflow: 'hidden',
        }}
      >
        {/* Header card */}
        <div style={{ border: `1.5px solid ${COLORS.ink}`, background: COLORS.surface, padding: 14 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <SwissBrandMark size={32} pulse={beat} />
              <div>
                <div style={{ fontFamily: FONTS.mono, fontSize: 13, fontWeight: 900 }}>ROOMSTAGE LITE</div>
                <div style={{ fontSize: 11, color: COLORS.ink3 }}>{deviceName}</div>
              </div>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 4 }}>
              <span style={{ fontFamily: FONTS.mono, fontSize: 10, padding: '2px 7px', border: `1px solid ${COLORS.ok}`, color: COLORS.ok, background: COLORS.okSoft, fontWeight: 700 }}>
                HTTPS · WORKLET
              </span>
              <span style={{ fontFamily: FONTS.mono, fontSize: 11, padding: '2px 8px', background: COLORS.ink, color: '#fff', fontWeight: 800 }}>
                {roleBadge}
              </span>
            </div>
          </div>

          <div style={{ marginTop: 12, paddingTop: 10, borderTop: `1px solid ${COLORS.rule}`, display: 'flex', alignItems: 'center', gap: 8 }}>
            <div style={{ width: 9, height: 9, borderRadius: '50%', background: COLORS.vermilion, opacity: 0.5 + beat * 0.5 }} />
            <div>
              <div style={{ fontSize: 14, fontWeight: 800 }}>正在同步收听</div>
              <div style={{ fontSize: 11, color: COLORS.ink3 }}>全屋合拍 · 误差稳定在 ±1ms 内</div>
            </div>
          </div>
        </div>

        {/* Transport + Default Background Keep-Alive */}
        <div style={{ border: `1.5px solid ${COLORS.ink}`, background: COLORS.surface, padding: 14 }}>
          <div
            style={{
              background: COLORS.ink,
              color: '#fff',
              textAlign: 'center',
              padding: '13px 0',
              fontSize: 15,
              fontWeight: 800,
              letterSpacing: '0.06em',
            }}
          >
            ■ 暂停收听
          </div>
          <div style={{ marginTop: 12, display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, color: COLORS.ink }}>
            <div style={{ width: 15, height: 15, background: COLORS.ink, color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 10, fontWeight: 900 }}>
              ✓
            </div>
            <span style={{ fontWeight: 700 }}>后台保活兼容路由（锁屏/切后台不断连）</span>
          </div>
        </div>

        {/* Now Playing & Global Master Volume */}
        <div style={{ border: `1.5px solid ${COLORS.ink}`, background: COLORS.surface, padding: 14 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
            <span style={{ fontFamily: FONTS.mono, fontSize: 10, fontWeight: 700, color: COLORS.ink3 }}>NOW PLAYING · 曲目与全局音量</span>
            <span style={{ fontFamily: FONTS.mono, fontSize: 10, padding: '2px 6px', border: `1px solid ${COLORS.ok}`, color: COLORS.ok, background: COLORS.okSoft }}>
              LIVE
            </span>
          </div>
          <div style={{ fontSize: 17, fontWeight: 800, color: COLORS.ink }}>{trackTitle}</div>
          <div style={{ fontSize: 12, color: COLORS.ink3, marginTop: 2 }}>{trackArtist}</div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.2fr 1fr', gap: 8, marginTop: 12 }}>
            <div style={{ border: `1.5px solid ${COLORS.ink}`, padding: '8px 0', textAlign: 'center', fontSize: 12, fontWeight: 700 }}>⏮ 上一首</div>
            <div style={{ background: COLORS.ink, color: '#fff', padding: '8px 0', textAlign: 'center', fontSize: 12, fontWeight: 700 }}>❚❚ 暂停</div>
            <div style={{ border: `1.5px solid ${COLORS.ink}`, padding: '8px 0', textAlign: 'center', fontSize: 12, fontWeight: 700 }}>下一首 ⏭</div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 14 }}>
            <span style={{ fontSize: 11.5, fontWeight: 700, padding: '3px 8px', border: `1.5px solid ${COLORS.ink}` }}>全局音量</span>
            <div style={{ flex: 1, height: 5, background: COLORS.rule, position: 'relative' }}>
              <div style={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: `${masterVolume}%`, background: COLORS.ink }} />
              <div style={{ position: 'absolute', left: `${masterVolume}%`, top: -6, width: 11, height: 17, background: COLORS.vermilion }} />
            </div>
            <span style={{ fontFamily: FONTS.mono, fontSize: 13, fontWeight: 800, minWidth: 38, textAlign: 'right' }}>{masterVolume}%</span>
          </div>
        </div>

        {/* Live Telemetry Card */}
        <div style={{ border: `1.5px solid ${COLORS.ink}`, background: COLORS.surface, padding: 14, flex: 1 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ fontFamily: FONTS.mono, fontSize: 10, color: COLORS.ink3, fontWeight: 700 }}>LIVE SYNC TRACE</span>
            <span style={{ fontFamily: FONTS.mono, fontSize: 14, fontWeight: 800, color: COLORS.ok }}>{errorMs}</span>
          </div>
          <svg viewBox="0 0 320 58" style={{ width: '100%', height: 64, marginTop: 8, background: COLORS.paper, border: `1px solid ${COLORS.rule}` }}>
            <rect x="0" y="21" width="320" height="16" fill={COLORS.okSoft} />
            <line x1="0" y1="29" x2="320" y2="29" stroke={COLORS.ok} strokeDasharray="3 3" strokeOpacity="0.6" />
            <polyline
              points={`0,29 40,${28 + beat * 2} 80,${30 - beat * 2} 120,29 160,${28 + beat * 1.5} 200,29 240,${30 - beat * 1.5} 280,29 320,28.5`}
              fill="none"
              stroke={COLORS.ok}
              strokeWidth="2.5"
            />
          </svg>
        </div>

        {/* Sleek Lock-Screen Curtain Overlay (demonstrates Background Keep-Alive!) */}
        {lockedScreenProgress > 0.01 && (
          <div
            style={{
              position: 'absolute',
              inset: 0,
              backgroundColor: COLORS.ink,
              color: '#fff',
              opacity: lockedScreenProgress,
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              padding: 24,
              gap: 22,
            }}
          >
            <div style={{ fontFamily: FONTS.mono, fontSize: 14, letterSpacing: '0.16em', color: '#4ade80', fontWeight: 700 }}>
              ● 锁屏后台保活运行中
            </div>
            <div style={{ fontFamily: FONTS.mono, fontSize: 72, fontWeight: 800, letterSpacing: '-0.03em' }}>13:20</div>

            {/* Lock-screen media widget */}
            <div
              style={{
                width: '100%',
                border: '1.5px solid rgba(255,255,255,0.28)',
                background: 'rgba(255,255,255,0.08)',
                padding: 16,
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <div style={{ fontSize: 15, fontWeight: 800 }}>{trackTitle}</div>
                  <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.65)', marginTop: 2 }}>RoomStage Lite · {roleBadge}</div>
                </div>
                <div style={{ display: 'flex', alignItems: 'flex-end', gap: 3, height: 22 }}>
                  {[0.55, 1.0, 0.72, 0.9].map((m, i) => (
                    <div
                      key={i}
                      style={{
                        width: 4,
                        height: `${Math.max(25, Math.round(beat * 100 * m))}%`,
                        backgroundColor: COLORS.vermilion,
                      }}
                    />
                  ))}
                </div>
              </div>
            </div>

            <div style={{ fontSize: 14, color: 'rgba(255,255,255,0.75)', textAlign: 'center', lineHeight: 1.5 }}>
              息屏放口袋、切微信聊天
              <br />
              依然稳播不断连
            </div>
          </div>
        )}

        {cursor}
      </div>
    </div>
  );
};
