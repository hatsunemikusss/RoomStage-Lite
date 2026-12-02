import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, SPRING_SNAPPY } from '../theme';
import { SceneFadeEnvelope, SwissBrandMark, SwissGridCanvas, SwissPill } from '../components/SwissPrimitives';

export const Scene07FastOutro: React.FC<{ durationInFrames: number }> = ({ durationInFrames }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isPortrait = height > width;
  const t = frame / fps;

  // 0.0-3.4s: Rapid-fire 4-beat benefit flash montage (0.8s each, synced with 65.4, 66.2, 67.0, 67.8s!)
  // 3.4-9.0s: Iconic Swiss brand lockup + GitHub download CTA
  const inMontage = t < 3.4;
  const flashItems = [
    { num: '01', big: '零额外硬件成本', sub: '电脑 · 蓝牙音箱 · 闲置手机全盘活', dark: true },
    { num: '02', big: '手机免装 App', sub: '扫码即连 · 息屏锁屏稳定后台保活', dark: false },
    { num: '03', big: '全屋 & 2.1 / 5.1', sub: '一声道一设备 · 粉红噪声一键校平响度', dark: true },
    { num: '04', big: '68 MB 绿色免装', sub: 'Windows 解压即用 · 完全免费开源', dark: false },
  ];
  const flashIdx = Math.min(3, Math.floor(Math.max(0, t - 0.1) / 0.8));
  const curFlash = flashItems[flashIdx];
  const flashLocalFrame = Math.max(0, frame - Math.round((0.1 + flashIdx * 0.8) * fps));
  const flashSpring = spring({ frame: flashLocalFrame, fps, config: SPRING_SNAPPY });

  const outroLocal = Math.max(0, frame - Math.round(3.4 * fps));
  const s1 = spring({ frame: outroLocal, fps, config: SPRING_SNAPPY });
  const s2 = spring({ frame: Math.max(0, outroLocal - 16), fps, config: SPRING_SNAPPY });
  const s3 = spring({ frame: Math.max(0, outroLocal - 34), fps, config: SPRING_SNAPPY });
  const pulse = 0.5 + 0.5 * Math.sin(t * Math.PI * 1.8);

  if (inMontage) {
    return (
      <SwissGridCanvas dark={curFlash.dark}>
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            textAlign: 'center',
            padding: isPortrait ? '0 56px' : '0 96px',
            transform: `scale(${0.9 + flashSpring * 0.1})`,
          }}
        >
          <div
            style={{
              fontFamily: FONTS.mono,
              fontSize: isPortrait ? 26 : 22,
              fontWeight: 900,
              color: COLORS.vermilion,
              letterSpacing: '0.2em',
              marginBottom: 16,
            }}
          >
            HIGHLIGHT {curFlash.num} / 04
          </div>
          <div
            style={{
              fontSize: isPortrait ? 86 : 112,
              fontWeight: 900,
              letterSpacing: '-0.03em',
              color: curFlash.dark ? '#fff' : COLORS.ink,
              lineHeight: 1.08,
            }}
          >
            {curFlash.big}
          </div>
          <div
            style={{
              marginTop: 22,
              fontSize: isPortrait ? 34 : 34,
              fontWeight: 600,
              color: curFlash.dark ? 'rgba(255,255,255,0.78)' : COLORS.ink2,
            }}
          >
            {curFlash.sub}
          </div>
        </div>
      </SwissGridCanvas>
    );
  }

  return (
    <SwissGridCanvas>
      <SceneFadeEnvelope durationInFrames={durationInFrames - Math.round(3.4 * fps)} fadeInFrames={8} fadeOutFrames={26}>
        <div
          style={{
            position: 'absolute',
            inset: 0,
            padding: isPortrait ? '150px 56px 140px' : '100px 96px 86px',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            textAlign: 'center',
          }}
        >
          <div style={{ transform: `scale(${s1})`, marginBottom: isPortrait ? 36 : 26 }}>
            <SwissBrandMark size={isPortrait ? 124 : 106} pulse={pulse} />
          </div>

          <div style={{ transform: `translateY(${(1 - s1) * 26}px)` }}>
            <h1 style={{ margin: 0, fontSize: isPortrait ? 80 : 92, fontWeight: 900, letterSpacing: '-0.03em', color: COLORS.ink }}>
              ROOMSTAGE LITE
            </h1>
            <div style={{ marginTop: 12, fontSize: isPortrait ? 40 : 38, fontWeight: 800, letterSpacing: '0.16em', color: COLORS.vermilion }}>
              全屋声场青春版 · v1.0.0
            </div>
          </div>

          <div
            style={{
              marginTop: isPortrait ? 48 : 36,
              transform: `translateY(${(1 - s2) * 22}px)`,
              opacity: interpolate(outroLocal, [14, 28], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
              backgroundColor: COLORS.ink,
              color: '#fff',
              padding: isPortrait ? '26px 34px' : '22px 48px',
              boxShadow: '0 22px 54px rgba(17,17,17,0.18)',
            }}
          >
            <div style={{ fontFamily: FONTS.mono, fontSize: isPortrait ? 16 : 14, letterSpacing: '0.16em', color: '#ff6961', fontWeight: 700, marginBottom: 8 }}>
              FREE &amp; OPEN SOURCE · WINDOWS PORTABLE ZIP
            </div>
            <div style={{ fontFamily: FONTS.mono, fontSize: isPortrait ? 28 : 34, fontWeight: 800 }}>
              github.com/hatsunemikusss/RoomStage-Lite
            </div>
          </div>

          <div
            style={{
              marginTop: isPortrait ? 40 : 30,
              display: 'flex',
              flexWrap: 'wrap',
              justifyContent: 'center',
              gap: 14,
              transform: `translateY(${(1 - s3) * 16}px)`,
              opacity: interpolate(outroLocal, [32, 46], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
            }}
          >
            <SwissPill text="★ STAR ON GITHUB" tone="vermilion" fontSize={isPortrait ? 20 : 16} />
            <SwissPill text="GNU GPL v3.0 免费开源" tone="outline" fontSize={isPortrait ? 20 : 16} />
            <SwissPill text="立即下载绿色版" tone="ok" fontSize={isPortrait ? 20 : 16} />
          </div>
        </div>
      </SceneFadeEnvelope>
    </SwissGridCanvas>
  );
};
