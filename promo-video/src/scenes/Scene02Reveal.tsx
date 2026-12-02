import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, SPRING_SNAPPY } from '../theme';
import { SceneFadeEnvelope, SwissBrandMark, SwissGridCanvas, SwissPill } from '../components/SwissPrimitives';

export const Scene02Reveal: React.FC<{ durationInFrames: number }> = ({ durationInFrames }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isPortrait = height > width;

  const sLogo = spring({ frame, fps, config: { damping: 14, stiffness: 260 } });
  const sTitle = spring({ frame: Math.max(0, frame - 10), fps, config: SPRING_SNAPPY });
  const sSub = spring({ frame: Math.max(0, frame - 28), fps, config: SPRING_SNAPPY });
  const sTags = spring({ frame: Math.max(0, frame - 48), fps, config: SPRING_SNAPPY });

  const ring1 = interpolate(frame, [0, 38], [0.4, 2.8], { extrapolateRight: 'clamp' });
  const ring1Op = interpolate(frame, [0, 10, 38], [0, 0.55, 0], { extrapolateRight: 'clamp' });
  const ring2 = interpolate(frame, [8, 46], [0.4, 3.4], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const ring2Op = interpolate(frame, [8, 18, 46], [0, 0.35, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });

  const beat = Math.max(0, Math.sin((frame / fps) * Math.PI * (128 / 30)));

  return (
    <SwissGridCanvas>
      <SceneFadeEnvelope durationInFrames={durationInFrames} fadeInFrames={4} fadeOutFrames={10}>
        <div
          style={{
            position: 'absolute',
            inset: 0,
            padding: isPortrait ? '150px 56px 130px' : '100px 90px 84px',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            textAlign: 'center',
          }}
        >
          {/* Sonic Shockwave Logo */}
          <div style={{ position: 'relative', display: 'flex', alignItems: 'center', justifyContent: 'center', marginBottom: isPortrait ? 44 : 30 }}>
            <div
              style={{
                position: 'absolute',
                width: 150,
                height: 150,
                borderRadius: '50%',
                border: `3px solid ${COLORS.vermilion}`,
                transform: `scale(${ring1})`,
                opacity: ring1Op,
              }}
            />
            <div
              style={{
                position: 'absolute',
                width: 150,
                height: 150,
                borderRadius: '50%',
                border: `2px solid ${COLORS.ink}`,
                transform: `scale(${ring2})`,
                opacity: ring2Op,
              }}
            />
            <div style={{ transform: `scale(${sLogo})` }}>
              <SwissBrandMark size={isPortrait ? 132 : 112} pulse={beat} />
            </div>
          </div>

          <div
            style={{
              transform: `translateY(${(1 - sTitle) * 34}px)`,
              opacity: interpolate(frame, [8, 20], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
            }}
          >
            <h1 style={{ margin: 0, fontSize: isPortrait ? 86 : 102, fontWeight: 900, letterSpacing: '-0.035em', lineHeight: 1.0 }}>
              ROOMSTAGE LITE
            </h1>
            <div style={{ marginTop: 14, fontSize: isPortrait ? 46 : 44, fontWeight: 800, letterSpacing: '0.18em', color: COLORS.vermilion }}>
              全屋声场青春版
            </div>
          </div>

          <div
            style={{
              marginTop: isPortrait ? 44 : 34,
              fontSize: isPortrait ? 36 : 34,
              fontWeight: 700,
              lineHeight: 1.45,
              maxWidth: isPortrait ? 880 : 1180,
              color: COLORS.ink,
              transform: `translateY(${(1 - sSub) * 24}px)`,
              opacity: interpolate(frame, [26, 40], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
            }}
          >
            零额外硬件，把电脑音箱、蓝牙音箱和闲置手机
            <br />
            瞬间合成一套<span style={{ backgroundColor: COLORS.ink, color: '#fff', padding: '2px 12px', margin: '0 6px' }}>零回声合拍</span>的全屋立体声
          </div>

          <div
            style={{
              marginTop: isPortrait ? 48 : 36,
              display: 'flex',
              flexWrap: 'wrap',
              justifyContent: 'center',
              gap: 14,
              transform: `translateY(${(1 - sTags) * 18}px)`,
              opacity: interpolate(frame, [46, 62], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
            }}
          >
            <SwissPill text="手机扫码免装 App" tone="dark" fontSize={isPortrait ? 20 : 17} />
            <SwissPill text="全屋音响 + 2.1 / 5.1 立体声" tone="vermilion" fontSize={isPortrait ? 20 : 17} />
            <SwissPill text="纯局域网 · 开源免费" tone="ok" fontSize={isPortrait ? 20 : 17} />
          </div>
        </div>
      </SceneFadeEnvelope>
    </SwissGridCanvas>
  );
};
