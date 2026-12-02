import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, SPRING_SNAPPY } from '../theme';
import { SceneFadeEnvelope, SwissGridCanvas } from '../components/SwissPrimitives';

export const Scene01Hook: React.FC<{ durationInFrames: number }> = ({ durationInFrames }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isPortrait = height > width;
  const t = frame / fps;

  // Beat pulses synced to 0.9, 1.8, 2.7, 3.6, 4.5, 5.4s (with +135ms & +205ms echo!)
  const beats = [0.9, 1.8, 2.7, 3.6, 4.5, 5.4];
  const hit = (lag: number) => {
    let v = 0;
    for (const b of beats) {
      const dt = t - (b + lag);
      if (dt >= 0 && dt < 0.3) v = Math.max(v, Math.exp(-dt * 14));
    }
    return v;
  };
  const hPc = hit(0);
  const hPhone = hit(0.135);
  const hBt = hit(0.205);

  const cards = [
    { name: '电脑音箱', sub: '0 ms 基准', lag: 0, pulse: hPc, delay: 14, bad: false },
    { name: '闲置手机', sub: '+135 ms 重影回声', lag: isPortrait ? 85 : 155, pulse: hPhone, delay: 34, bad: true },
    { name: '蓝牙音箱', sub: '+205 ms 严重拖拍', lag: isPortrait ? 135 : 240, pulse: hBt, delay: 54, bad: true },
  ];

  const wipeUp = interpolate(frame, [durationInFrames - 18, durationInFrames], [100, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const headlineSpring = spring({ frame, fps, config: SPRING_SNAPPY });

  return (
    <SwissGridCanvas dark>
      <SceneFadeEnvelope durationInFrames={durationInFrames} fadeInFrames={10} fadeOutFrames={0}>
        <div
          style={{
            position: 'absolute',
            inset: 0,
            padding: isPortrait ? '138px 52px 118px' : '110px 92px 86px',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
          }}
        >
          {/* Punchy Hook Headline */}
          <div style={{ transform: `translateY(${(1 - headlineSpring) * 38}px)` }}>
            <div
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 10,
                padding: '6px 14px',
                border: `1.5px solid ${COLORS.vermilion}`,
                backgroundColor: 'rgba(225, 38, 28, 0.16)',
                fontFamily: FONTS.mono,
                fontSize: isPortrait ? 18 : 15,
                fontWeight: 800,
                color: '#ff6961',
                letterSpacing: '0.1em',
              }}
            >
              ● 闲置设备，别再吃灰
            </div>
            <h1
              style={{
                margin: '20px 0 0',
                fontSize: isPortrait ? 68 : 80,
                fontWeight: 900,
                lineHeight: 1.08,
                letterSpacing: '-0.03em',
                color: COLORS.surface,
              }}
            >
              电脑、蓝牙、旧手机
              <br />
              一起放歌总有<span style={{ color: COLORS.vermilion }}>回声拖拍</span>？
            </h1>
          </div>

          {/* 3 Kinetic Echo Cards */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: isPortrait ? 24 : 18 }}>
            {cards.map((c) => {
              const sp = spring({ frame: Math.max(0, frame - c.delay), fps, config: SPRING_SNAPPY });
              const op = interpolate(frame - c.delay, [0, 10], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
              const shakeX = c.bad ? c.pulse * 8 : 0;
              return (
                <div
                  key={c.name}
                  style={{
                    opacity: op,
                    transform: `translate3d(${shakeX}px, ${(1 - sp) * 32}px, 0)`,
                    border: `2px solid ${c.bad ? 'rgba(225,38,28,0.65)' : 'rgba(255,255,255,0.3)'}`,
                    backgroundColor: c.bad ? `rgba(225, 38, 28, ${0.06 + c.pulse * 0.12})` : 'rgba(255,255,255,0.04)',
                    padding: isPortrait ? '20px 24px' : '16px 24px',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                    <span style={{ fontSize: isPortrait ? 28 : 24, fontWeight: 800, color: '#fff' }}>{c.name}</span>
                    <span style={{ fontFamily: FONTS.mono, fontSize: isPortrait ? 22 : 19, fontWeight: 800, color: c.bad ? '#ff6961' : '#d5d3cc' }}>
                      {c.sub}
                    </span>
                  </div>
                  <div style={{ position: 'relative', height: isPortrait ? 38 : 30, backgroundColor: 'rgba(255,255,255,0.06)' }}>
                    <div style={{ position: 'absolute', left: 90, top: 0, bottom: 0, width: 2, backgroundColor: 'rgba(255,255,255,0.4)' }} />
                    <div
                      style={{
                        position: 'absolute',
                        left: 90 + c.lag,
                        top: 3,
                        bottom: 3,
                        width: isPortrait ? 210 : 320,
                        backgroundColor: c.bad ? COLORS.vermilion : '#ffffff',
                        opacity: 0.4 + c.pulse * 0.6,
                        transform: `scaleY(${0.7 + c.pulse * 0.3})`,
                        display: 'flex',
                        alignItems: 'center',
                        paddingLeft: 12,
                        fontFamily: FONTS.mono,
                        fontSize: 13,
                        fontWeight: 800,
                        color: c.bad ? '#fff' : COLORS.ink,
                      }}
                    >
                      {c.bad ? 'ECHO · 不同步' : 'BEAT'}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          <div
            style={{
              fontSize: isPortrait ? 28 : 25,
              fontWeight: 600,
              color: 'rgba(255,255,255,0.8)',
              opacity: interpolate(frame, [160, 185], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
            }}
          >
            普通软件只能凑合连，听两秒就重影串拍……<span style={{ color: '#fff', fontWeight: 800 }}>直到现在。</span>
          </div>
        </div>

        {/* Fast Swiss paper upward whip-wipe transition */}
        <div
          style={{
            position: 'absolute',
            inset: 0,
            backgroundColor: COLORS.paper,
            transform: `translateY(${wipeUp}%)`,
          }}
        />
      </SceneFadeEnvelope>
    </SwissGridCanvas>
  );
};
