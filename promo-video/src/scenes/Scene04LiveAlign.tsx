import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, SPRING_CAMERA, SPRING_SNAPPY } from '../theme';
import { CameraRig, SwissCursor } from '../components/CameraRig';
import { LiveDesktopUI } from '../components/LiveDesktopUI';
import { SceneFadeEnvelope, SwissGridCanvas, SwissPill } from '../components/SwissPrimitives';

export const Scene04LiveAlign: React.FC<{ durationInFrames: number }> = ({ durationInFrames }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isPortrait = height > width;
  const t = frame / fps;

  // 0.0-2.0s: Zoom into "一键声学对齐" button and click at t=1.2s (f72)
  // 2.0-11.0s: Dynamic Room Sound-Wave Stage -> Chirp 1 (2.8s) -> Chirp 2 (4.3s) -> SNAP ALIGNED (5.8s) -> 3 unison beats (7.0, 7.47, 7.94s)!
  const inStage = frame >= 120;
  const stageSpring = spring({ frame: Math.max(0, frame - 120), fps, config: SPRING_SNAPPY });

  const wave1 = interpolate(t, [2.75, 3.85], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const wave2 = interpolate(t, [4.25, 5.35], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const snapP = spring({ frame: Math.max(0, frame - Math.round(5.7 * fps)), fps, config: SPRING_SNAPPY });

  let unisonPulse = 0;
  for (const bt of [7.0, 7.47, 7.94]) {
    const dt = t - bt;
    if (dt >= 0 && dt < 0.35) unisonPulse = Math.max(unisonPulse, Math.exp(-dt * 12));
  }

  const devices = [
    { name: 'PC 扬声器', sub: '实测 5 ms', initOffset: 0, wave: wave1, color: COLORS.ink },
    { name: '小爱蓝牙音箱', sub: '自动抵消 189 ms 蓝牙延迟', initOffset: isPortrait ? 130 : 210, wave: wave1 * 0.6, color: COLORS.ink2 },
    { name: 'iPhone 16 Pro', sub: '自动抵消 Wi-Fi & 手机缓冲', initOffset: isPortrait ? 165 : 260, wave: wave2, color: COLORS.vermilion },
    { name: '小米 15 Ultra', sub: '同麦基线自动对齐', initOffset: isPortrait ? 145 : 230, wave: wave2, color: COLORS.vermilion },
  ];

  return (
    <SwissGridCanvas>
      <SceneFadeEnvelope durationInFrames={durationInFrames} fadeInFrames={8} fadeOutFrames={10}>
        {/* Shot A (0-2.0s): Snappy Camera Zoom onto the real "一键声学对齐" Button */}
        {!inStage && (
          <CameraRig
            camera={{
              scale: interpolate(frame, [0, 120], [isPortrait ? 1.15 : 1.55, isPortrait ? 1.4 : 1.95]),
              x: isPortrait ? -290 : -430,
              y: isPortrait ? 310 : 300,
              rotateY: 6,
              rotateX: 4,
            }}
            style={{ position: 'absolute', inset: 0 }}
          >
            <LiveDesktopUI
              pcChecked
              btChecked
              phonesConnected={2}
              broadcasting={false}
              calibrated={frame >= 75}
              cursor={
                <SwissCursor
                  x={interpolate(frame, [10, 68], [920, 1085], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })}
                  y={interpolate(frame, [10, 68], [130, 30], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })}
                  clickAtFrames={[72]}
                />
              }
            />
          </CameraRig>
        )}

        {/* Shot B (2.0-11.0s): Intuitive User-Friendly Acoustic Auto-Align Stage */}
        {inStage && (
          <div
            style={{
              position: 'absolute',
              inset: 0,
              padding: isPortrait ? '122px 48px 108px' : '94px 76px 80px',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
              opacity: interpolate(frame - 120, [0, 12], [0, 1], { extrapolateRight: 'clamp' }),
              transform: `scale(${0.96 + stageSpring * 0.04})`,
            }}
          >
            {/* Headline */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', flexWrap: 'wrap', gap: 12 }}>
              <div>
                <SwissPill
                  text={snapP > 0.6 ? '✓ ALIGNED · 全屋零回声合拍' : '● LISTENING · 正在听声自动校准'}
                  tone={snapP > 0.6 ? 'ok' : 'vermilion'}
                  fontSize={isPortrait ? 18 : 15}
                />
                <h2 style={{ margin: '14px 0 0', fontSize: isPortrait ? 52 : 52, fontWeight: 900, letterSpacing: '-0.025em' }}>
                  点一下，自动听声对齐
                </h2>
                <div style={{ fontSize: isPortrait ? 24 : 22, color: COLORS.ink2, marginTop: 6 }}>
                  {snapP > 0.6
                    ? '无论蓝牙音箱还是不同品牌手机，自动拉齐到同一拍——听一整晚也不飘。'
                    : '电脑麦或手机麦自动听取每台设备发声，瞬间测出真实延迟差。'}
                </div>
              </div>
              <div
                style={{
                  border: `2px solid ${snapP > 0.6 ? COLORS.ok : COLORS.ink}`,
                  backgroundColor: snapP > 0.6 ? COLORS.okSoft : COLORS.surface,
                  padding: '12px 22px',
                  fontFamily: FONTS.mono,
                  fontSize: isPortrait ? 22 : 20,
                  fontWeight: 900,
                  color: snapP > 0.6 ? COLORS.ok : COLORS.ink,
                }}
              >
                {snapP > 0.6 ? 'SYNC LOCKED · ±1ms' : 'MEASURING...'}
              </div>
            </div>

            {/* Dynamic Live Alignment Tracks */}
            <div
              style={{
                position: 'relative',
                backgroundColor: COLORS.surface,
                border: `2px solid ${COLORS.ink}`,
                padding: isPortrait ? '30px 26px' : '28px 34px',
                display: 'flex',
                flexDirection: 'column',
                gap: isPortrait ? 24 : 20,
                boxShadow: '0 20px 56px rgba(17,17,17,0.10)',
              }}
            >
              {/* Synchronized Emerald Vertical Beat Line */}
              <div
                style={{
                  position: 'absolute',
                  right: isPortrait ? 46 : 74,
                  top: 20,
                  bottom: 20,
                  width: 4,
                  backgroundColor: snapP > 0.5 ? COLORS.ok : COLORS.rule,
                  boxShadow: unisonPulse > 0.05 ? `0 0 ${28 * unisonPulse}px ${COLORS.ok}` : 'none',
                }}
              />

              {devices.map((d) => {
                // Before snap: bars sit at staggered misaligned offsets; at snapP=1: ALL snap flush to the exact right beat line!
                const curOffset = d.initOffset * (1 - snapP);
                const aligned = snapP > 0.75;
                return (
                  <div key={d.name}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, paddingRight: isPortrait ? 30 : 54 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                        <span style={{ fontSize: isPortrait ? 24 : 21, fontWeight: 800 }}>{d.name}</span>
                        {!aligned && d.wave > 0.02 && d.wave < 0.98 && (
                          <span
                            style={{
                              fontFamily: FONTS.mono,
                              fontSize: 13,
                              fontWeight: 800,
                              color: COLORS.vermilion,
                              padding: '2px 8px',
                              background: COLORS.vermilionSoft,
                              border: `1px solid ${COLORS.vermilion}`,
                            }}
                          >
                            ))) 扫频测距中
                          </span>
                        )}
                      </div>
                      <span style={{ fontFamily: FONTS.mono, fontSize: isPortrait ? 18 : 16, fontWeight: 700, color: aligned ? COLORS.ok : COLORS.ink3 }}>
                        {aligned ? '✓ 已齐拍锁定' : d.sub}
                      </span>
                    </div>

                    <div
                      style={{
                        position: 'relative',
                        height: isPortrait ? 42 : 36,
                        backgroundColor: COLORS.paper,
                        border: `1px solid ${COLORS.rule}`,
                        marginRight: isPortrait ? 20 : 40,
                        overflow: 'hidden',
                      }}
                    >
                      {/* Expanding acoustic ripple during sweep */}
                      {!aligned && d.wave > 0.02 && d.wave < 0.98 && (
                        <div
                          style={{
                            position: 'absolute',
                            left: `${d.wave * 85}%`,
                            top: 0,
                            bottom: 0,
                            width: 70,
                            background: 'linear-gradient(90deg, transparent, rgba(225,38,28,0.45), transparent)',
                          }}
                        />
                      )}

                      {/* Beat block sliding smoothly into exact alignment! */}
                      <div
                        style={{
                          position: 'absolute',
                          right: curOffset,
                          top: 4,
                          bottom: 4,
                          width: isPortrait ? 260 : 380,
                          backgroundColor: aligned ? COLORS.ok : d.color,
                          transform: `scaleY(${1 + unisonPulse * 0.16})`,
                          boxShadow: unisonPulse > 0.1 && aligned ? `0 0 18px rgba(21,128,61,0.55)` : 'none',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'flex-end',
                          paddingRight: 16,
                          fontFamily: FONTS.mono,
                          fontSize: 14,
                          fontWeight: 800,
                          color: '#fff',
                        }}
                      >
                        {aligned ? (unisonPulse > 0.25 ? '● BEAT SYNCED!' : 'LOCKED · 0ms 回声') : 'OFFSET'}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Bottom benefit strip */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 16 }}>
              {[
                { t: '支持蓝牙音箱', s: '自动吃掉 200ms 蓝牙延迟' },
                { t: '支持多台手机', s: 'iPhone / Android 全部齐拍' },
                { t: '长听不漂移', s: '连续听歌数小时依然稳如磐石' },
              ].map((b) => (
                <div key={b.t} style={{ background: COLORS.surface, border: `1.5px solid ${COLORS.ink}`, padding: isPortrait ? '16px' : '14px 18px' }}>
                  <div style={{ fontSize: isPortrait ? 22 : 19, fontWeight: 800, color: COLORS.ink }}>{b.t}</div>
                  <div style={{ fontSize: isPortrait ? 16 : 14.5, color: COLORS.ink2, marginTop: 4 }}>{b.s}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      </SceneFadeEnvelope>
    </SwissGridCanvas>
  );
};
