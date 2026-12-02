import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS } from '../theme';

export interface CameraState {
  scale: number;
  x: number;
  y: number;
  rotateX?: number;
  rotateY?: number;
}

export const CameraRig: React.FC<{
  camera: CameraState;
  children: React.ReactNode;
  style?: React.CSSProperties;
}> = ({ camera, children, style }) => {
  const { rotateX = 0, rotateY = 0, scale, x, y } = camera;
  return (
    <div
      style={{
        perspective: 1800,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        ...style,
      }}
    >
      <div
        style={{
          transform: `translate3d(${x}px, ${y}px, 0) scale(${scale}) rotateX(${rotateX}deg) rotateY(${rotateY}deg)`,
          transformStyle: 'preserve-3d',
          willChange: 'transform',
        }}
      >
        {children}
      </div>
    </div>
  );
};

export const SwissCursor: React.FC<{
  x: number;
  y: number;
  clickAtFrames?: number[];
  visible?: boolean;
}> = ({ x, y, clickAtFrames = [], visible = true }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (!visible) return null;

  let pressScale = 1;
  const ripples: Array<{ key: number; progress: number }> = [];
  for (const cf of clickAtFrames) {
    const dt = frame - cf;
    if (dt >= 0 && dt < 28) {
      const p = spring({ frame: dt, fps, config: { damping: 16, stiffness: 260 } });
      ripples.push({ key: cf, progress: p });
    }
    if (dt >= -2 && dt < 10) {
      pressScale = Math.min(pressScale, dt < 4 ? 0.82 : 1.0);
    }
  }

  return (
    <div
      style={{
        position: 'absolute',
        left: x,
        top: y,
        pointerEvents: 'none',
        zIndex: 99,
      }}
    >
      {ripples.map((r) => (
        <div
          key={r.key}
          style={{
            position: 'absolute',
            left: -24,
            top: -24,
            width: 48,
            height: 48,
            borderRadius: '50%',
            border: `3px solid ${COLORS.vermilion}`,
            transform: `scale(${0.25 + r.progress * 1.45})`,
            opacity: interpolate(r.progress, [0, 0.35, 1], [0.95, 0.75, 0], { extrapolateRight: 'clamp' }),
          }}
        />
      ))}
      <svg
        width="34"
        height="34"
        viewBox="0 0 28 28"
        style={{
          transform: `scale(${pressScale})`,
          filter: 'drop-shadow(0 4px 10px rgba(0,0,0,0.32))',
        }}
      >
        <path
          d="M4 3 L4 23 L9.5 18 L14 25.5 L17.2 23.8 L12.8 16.5 L20.5 16.5 Z"
          fill={COLORS.ink}
          stroke="#ffffff"
          strokeWidth="2"
          strokeLinejoin="miter"
        />
      </svg>
    </div>
  );
};
