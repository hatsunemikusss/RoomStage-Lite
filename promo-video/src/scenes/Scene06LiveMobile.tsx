import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, SPRING_CAMERA, SPRING_SNAPPY } from '../theme';
import { CameraRig, SwissCursor } from '../components/CameraRig';
import { LiveMobileUI } from '../components/LiveMobileUI';
import { SceneFadeEnvelope, SwissGridCanvas, SwissPill } from '../components/SwissPrimitives';

export const Scene06LiveMobile: React.FC<{ durationInFrames: number }> = ({ durationInFrames }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isPortrait = height > width;
  const t = frame / fps;

  // Scene starts at global 46.0s (duration 12s):
  // 0.0-3.2s: Phone floats in -> tap "下一首" at t=3.2s (f192) -> song switches live!
  // 5.8-7.4s: Drag Global Volume slider 68% -> 92%!
  // 8.6-12.0s: Lock screen drops cleanly -> music keeps bouncing in background keep-alive!
  const trackSkipped = t >= 3.2;
  const trackTitle = trackSkipped ? '晴天 (Sunny Day)' : '夜曲 (Nocturne)';
  const trackArtist = trackSkipped ? '网易云音乐 · 已切歌播放中' : '网易云音乐 · 播放中';

  const masterVol = Math.round(
    interpolate(t, [5.8, 7.6], [68, 92], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
  );

  const lockProgress = interpolate(t, [8.6, 9.15], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });

  const sPhone = spring({ frame, fps, config: SPRING_CAMERA });
  const rotY = interpolate(t, [0, 6, 12], [10, -4, 6]);
  const rotX = interpolate(t, [0, 12], [4, -2]);
  const beat = 0.5 + 0.5 * Math.sin(t * Math.PI * (128 / 30));

  // Pixel-exact cursor inside 364x704 inner mobile screen:
  // "下一首 ⏭": (296, 382) | Global Volume slider thumb: (226, 422) -> (274, 422)
  const curX =
    t < 4.5
      ? interpolate(t, [1.8, 3.1], [190, 292], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
      : interpolate(t, [5.2, 5.8, 7.6], [292, 222, 270], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const curY =
    t < 4.5
      ? interpolate(t, [1.8, 3.1], [470, 379], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
      : interpolate(t, [5.2, 5.8], [379, 419], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });

  const cards = [
    {
      num: '01',
      title: '手机反向遥控电脑切歌',
      desc: '躺在沙发直接切歌、暂停，兼容网易云、QQ音乐、Spotify 与浏览器。',
      active: t >= 1.2 && t < 5.2,
      delay: 14,
    },
    {
      num: '02',
      title: '一指同步全屋全局音量',
      desc: `滑动即可同步控制电脑、蓝牙音箱与所有手机音量（当前 ${masterVol}%）。`,
      active: t >= 5.2 && t < 8.5,
      delay: 36,
    },
    {
      num: '03',
      title: '支持后台保活',
      desc: '息屏放进兜里、切去聊微信，音乐照样丝滑稳播不断连。',
      active: t >= 8.5,
      delay: 58,
    },
  ];

  return (
    <SwissGridCanvas>
      <SceneFadeEnvelope durationInFrames={durationInFrames} fadeInFrames={10} fadeOutFrames={10}>
        <div
          style={{
            position: 'absolute',
            inset: 0,
            padding: isPortrait ? '116px 48px 104px' : '92px 84px 76px',
            display: 'flex',
            flexDirection: isPortrait ? 'column' : 'row',
            alignItems: 'center',
            justifyContent: 'center',
            gap: isPortrait ? 32 : 76,
          }}
        >
          {/* 3D Live Interactive Mobile Phone */}
          <CameraRig
            camera={{
              scale: (isPortrait ? 1.02 : 1.08) * (0.9 + sPhone * 0.1),
              x: 0,
              y: (1 - sPhone) * 45,
              rotateX: rotX,
              rotateY: rotY,
            }}
          >
            <LiveMobileUI
              deviceName="iPhone 16 Pro"
              roleBadge="L · 左声道"
              trackTitle={trackTitle}
              trackArtist={trackArtist}
              masterVolume={masterVol}
              beat={beat}
              lockedScreenProgress={lockProgress}
              errorMs="+0.6 ms"
              cursor={
                <SwissCursor
                  x={curX}
                  y={curY}
                  clickAtFrames={[Math.round(3.2 * fps), Math.round(5.8 * fps)]}
                  visible={t >= 1.6 && t < 8.4}
                />
              }
            />
          </CameraRig>

          {/* Right / Bottom Interactive Callouts */}
          <div style={{ flex: 1, width: isPortrait ? '100%' : 'auto', display: 'flex', flexDirection: 'column', gap: isPortrait ? 16 : 20 }}>
            <div>
              <SwissPill
                text={lockProgress > 0.5 ? '● LOCK SCREEN KEEP-ALIVE' : 'POCKET CONTROLLER'}
                tone={lockProgress > 0.5 ? 'ok' : 'dark'}
                fontSize={isPortrait ? 18 : 14}
              />
              <h2 style={{ margin: '14px 0 0', fontSize: isPortrait ? 48 : 52, fontWeight: 900, lineHeight: 1.12, letterSpacing: '-0.025em' }}>
                既是无线音箱，
                <br />
                更是掌上全屋遥控器
              </h2>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: isPortrait ? 14 : 16, marginTop: 6 }}>
              {cards.map((c) => {
                const sp = spring({ frame: Math.max(0, frame - c.delay), fps, config: SPRING_SNAPPY });
                const op = interpolate(frame - c.delay, [0, 12], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
                return (
                  <div
                    key={c.num}
                    style={{
                      opacity: op,
                      transform: `translateX(${(1 - sp) * 24 + (c.active ? 8 : 0)}px)`,
                      backgroundColor: c.active ? COLORS.surface : 'rgba(255,255,255,0.62)',
                      border: `2px solid ${c.active ? COLORS.ink : COLORS.rule}`,
                      borderLeft: `6px solid ${c.active ? (c.num === '03' ? COLORS.ok : COLORS.vermilion) : COLORS.rule}`,
                      padding: isPortrait ? '18px 22px' : '20px 24px',
                      boxShadow: c.active ? '0 14px 36px rgba(17,17,17,0.09)' : 'none',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 6 }}>
                      <span style={{ fontFamily: FONTS.mono, fontSize: 16, fontWeight: 900, color: c.active ? COLORS.vermilion : COLORS.ink3 }}>
                        {c.num}
                      </span>
                      <span style={{ fontSize: isPortrait ? 24 : 23, fontWeight: 800, color: COLORS.ink }}>{c.title}</span>
                    </div>
                    <div style={{ fontSize: isPortrait ? 18 : 17, color: COLORS.ink2, lineHeight: 1.48 }}>{c.desc}</div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </SceneFadeEnvelope>
    </SwissGridCanvas>
  );
};
