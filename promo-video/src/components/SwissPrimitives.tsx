import React from 'react';
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, SPRING_CRISP, TOTAL_FRAMES } from '../theme';

export const SwissBrandMark: React.FC<{ size?: number; pulse?: number }> = ({ size = 44, pulse = 0 }) => {
  const stroke = Math.max(2, size * 0.06);
  const dotR = size * 0.16 * (1 + pulse * 0.14);
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} style={{ display: 'block', flexShrink: 0 }}>
      <rect
        x={stroke / 2}
        y={stroke / 2}
        width={size - stroke}
        height={size - stroke}
        fill={COLORS.paper}
        stroke={COLORS.ink}
        strokeWidth={stroke}
      />
      <circle
        cx={size / 2}
        cy={size / 2}
        r={size * 0.33}
        fill="none"
        stroke={COLORS.ink}
        strokeWidth={stroke * 1.05}
      />
      <circle cx={size / 2} cy={size / 2} r={dotR} fill={COLORS.vermilion} />
    </svg>
  );
};

export const SwissGridCanvas: React.FC<{
  dark?: boolean;
  children: React.ReactNode;
}> = ({ dark = false, children }) => {
  const { width, height } = useVideoConfig();
  const bg = dark ? COLORS.ink : COLORS.paper;
  const lineColor = dark ? 'rgba(255,255,255,0.06)' : 'rgba(17,17,17,0.045)';
  const step = width > height ? 80 : 60;

  return (
    <AbsoluteFill
      style={{
        backgroundColor: bg,
        backgroundImage: `linear-gradient(to right, ${lineColor} 1px, transparent 1px), linear-gradient(to bottom, ${lineColor} 1px, transparent 1px)`,
        backgroundSize: `${step}px ${step}px`,
        fontFamily: FONTS.sans,
        color: dark ? COLORS.surface : COLORS.ink,
        overflow: 'hidden',
      }}
    >
      {children}
    </AbsoluteFill>
  );
};

export const SwissChromeFrame: React.FC<{
  sectionNum: string;
  sectionLabel: string;
  globalFrame: number;
  dark?: boolean;
}> = ({ sectionNum, sectionLabel, globalFrame, dark = false }) => {
  const { width, height } = useVideoConfig();
  const isPortrait = height > width;
  const padX = isPortrait ? 48 : 64;
  const topY = isPortrait ? 44 : 30;
  const botY = isPortrait ? 44 : 28;
  const progress = Math.min(1, Math.max(0, globalFrame / TOTAL_FRAMES));
  const fg = dark ? 'rgba(255,255,255,0.72)' : COLORS.ink2;
  const muted = dark ? 'rgba(255,255,255,0.35)' : COLORS.ink3;
  const rule = dark ? 'rgba(255,255,255,0.16)' : COLORS.rule;

  const sec = (globalFrame / 60).toFixed(1).padStart(4, '0');

  return (
    <AbsoluteFill style={{ pointerEvents: 'none' }}>
      {/* Top editorial rail */}
      <div
        style={{
          position: 'absolute',
          top: topY,
          left: padX,
          right: padX,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          borderBottom: `1px solid ${rule}`,
          paddingBottom: 12,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div
            style={{
              width: 10,
              height: 10,
              borderRadius: '50%',
              backgroundColor: COLORS.vermilion,
            }}
          />
          <span
            style={{
              fontFamily: FONTS.mono,
              fontSize: isPortrait ? 18 : 15,
              fontWeight: 700,
              letterSpacing: '0.12em',
              color: dark ? COLORS.surface : COLORS.ink,
            }}
          >
            ROOMSTAGE LITE
          </span>
          {!isPortrait && (
            <span
              style={{
                fontFamily: FONTS.sans,
                fontSize: 14,
                color: muted,
                marginLeft: 4,
              }}
            >
              全屋声场青春版 · v1.0
            </span>
          )}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          <span
            style={{
              fontFamily: FONTS.mono,
              fontSize: isPortrait ? 16 : 14,
              fontWeight: 700,
              letterSpacing: '0.1em',
              color: fg,
            }}
          >
            {sectionNum} / 07 · {sectionLabel}
          </span>
        </div>
      </div>

      {/* Bottom progress hairline + timecode */}
      <div
        style={{
          position: 'absolute',
          bottom: botY,
          left: padX,
          right: padX,
          display: 'flex',
          alignItems: 'center',
          gap: 18,
        }}
      >
        <span
          style={{
            fontFamily: FONTS.mono,
            fontSize: isPortrait ? 15 : 13,
            color: muted,
            letterSpacing: '0.08em',
            minWidth: 74,
          }}
        >
          T+{sec}s
        </span>
        <div
          style={{
            flex: 1,
            height: 3,
            backgroundColor: rule,
            position: 'relative',
          }}
        >
          <div
            style={{
              position: 'absolute',
              left: 0,
              top: 0,
              bottom: 0,
              width: `${progress * 100}%`,
              backgroundColor: COLORS.vermilion,
            }}
          />
        </div>
        <span
          style={{
            fontFamily: FONTS.mono,
            fontSize: isPortrait ? 15 : 13,
            color: muted,
            letterSpacing: '0.08em',
          }}
        >
          48kHz · GPL-3.0
        </span>
      </div>
    </AbsoluteFill>
  );
};

export const SwissPill: React.FC<{
  text: string;
  tone?: 'dark' | 'vermilion' | 'ok' | 'outline';
  fontSize?: number;
}> = ({ text, tone = 'outline', fontSize = 15 }) => {
  const styles: Record<string, React.CSSProperties> = {
    dark: { background: COLORS.ink, color: COLORS.surface, border: `1.5px solid ${COLORS.ink}` },
    vermilion: { background: COLORS.vermilion, color: COLORS.surface, border: `1.5px solid ${COLORS.vermilion}` },
    ok: { background: COLORS.okSoft, color: COLORS.ok, border: `1.5px solid ${COLORS.ok}` },
    outline: { background: COLORS.surface, color: COLORS.ink, border: `1.5px solid ${COLORS.ink}` },
  };
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        padding: '6px 14px',
        fontFamily: FONTS.mono,
        fontSize,
        fontWeight: 700,
        letterSpacing: '0.08em',
        ...styles[tone],
      }}
    >
      {text}
    </span>
  );
};

export const RevealBlock: React.FC<{
  delayFrames?: number;
  offsetY?: number;
  children: React.ReactNode;
  style?: React.CSSProperties;
}> = ({ delayFrames = 0, offsetY = 26, children, style }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({
    frame: Math.max(0, frame - delayFrames),
    fps,
    config: SPRING_CRISP,
  });
  const opacity = interpolate(frame - delayFrames, [0, 12], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  return (
    <div
      style={{
        opacity,
        transform: `translateY(${(1 - p) * offsetY}px)`,
        ...style,
      }}
    >
      {children}
    </div>
  );
};

export const SceneFadeEnvelope: React.FC<{
  durationInFrames: number;
  fadeInFrames?: number;
  fadeOutFrames?: number;
  children: React.ReactNode;
}> = ({ durationInFrames, fadeInFrames = 14, fadeOutFrames = 14, children }) => {
  const frame = useCurrentFrame();
  const inOp =
    fadeInFrames > 0
      ? interpolate(frame, [0, fadeInFrames], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
      : 1;
  const outOp =
    fadeOutFrames > 0
      ? interpolate(frame, [durationInFrames - fadeOutFrames, durationInFrames], [1, 0], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
        })
      : 1;
  return <AbsoluteFill style={{ opacity: Math.min(inOp, outOp) }}>{children}</AbsoluteFill>;
};
