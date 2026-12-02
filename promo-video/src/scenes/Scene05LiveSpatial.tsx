import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, SPRING_CAMERA } from '../theme';
import { CameraRig, SwissCursor } from '../components/CameraRig';
import { LiveDesktopUI } from '../components/LiveDesktopUI';
import { SceneFadeEnvelope, SwissGridCanvas, SwissPill } from '../components/SwissPrimitives';

export const Scene05LiveSpatial: React.FC<{ durationInFrames: number }> = ({ durationInFrames }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isPortrait = height > width;
  const t = frame / fps;

  // Scene starts at global 37.0s (duration 16s):
  // 0.0-3.2s: Whole-Home Mode (ALL FULL)
  // 3.2-7.6s: Click SPATIAL -> 2.0 Stereo L/R (synced to stereo chimes at local 4.2, 5.1, 6.0, 6.9s!)
  // 7.6-11.8s: Click 2.1 SUB -> LR24 120Hz Bass drop (7.8-11.6s) + preview 5.1 Cinema at 10.2s!
  // 11.8-16.0s: Click Pink Noise L/R balance -> drag iPhone dB slider 0.0 -> +2.5 dB!
  const spatialMode = t >= 3.2 ? 'multi_stereo' : 'whole_home';
  const spatialPreset = t < 7.6 ? 'stereo_2_0' : t < 10.4 ? 'sub_2_1' : 'cinema_5_1';

  let testingChannel: 'L' | 'R' | 'SUB' | null = null;
  if ((t >= 4.1 && t < 4.9) || (t >= 5.9 && t < 6.7) || (t >= 12.3 && t < 13.4)) testingChannel = 'L';
  else if ((t >= 5.0 && t < 5.8) || (t >= 6.8 && t < 7.5) || (t >= 13.5 && t < 14.6)) testingChannel = 'R';
  else if (t >= 7.8 && t < 10.2) testingChannel = 'SUB';

  const phone1Db = interpolate(t, [12.8, 14.8], [0.0, 2.5], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  // Dynamic 3D Camera Choreography following the user's eye!
  const zoomSpatial = spring({ frame: Math.max(0, frame - Math.round(3.3 * fps)), fps, config: SPRING_CAMERA });
  const focusStage = spring({ frame: Math.max(0, frame - Math.round(7.6 * fps)), fps, config: SPRING_CAMERA });
  const focusLoudness = spring({ frame: Math.max(0, frame - Math.round(11.8 * fps)), fps, config: SPRING_CAMERA });

  const baseScale = isPortrait ? 0.80 : 0.94;
  const scale =
    baseScale +
    zoomSpatial * (isPortrait ? 0.34 : 0.32) +
    focusStage * (isPortrait ? 0.08 : 0.06) +
    focusLoudness * (isPortrait ? 0.14 : 0.12);

  const camX =
    0 -
    zoomSpatial * (isPortrait ? 60 : 80) -
    focusStage * (isPortrait ? 200 : 120) +
    focusLoudness * (isPortrait ? 390 : 300);

  const camY =
    (isPortrait ? 40 : 16) +
    zoomSpatial * (isPortrait ? 130 : 130) -
    focusLoudness * (isPortrait ? 40 : 35);

  const rotY = -3 + zoomSpatial * 5 - focusStage * 6 + focusLoudness * 8;
  const rotX = 4 - zoomSpatial * 2;

  // Pixel-exact cursor path inside 1280x780 desktop UI:
  // "多设备立体声·SPATIAL": (1165, 166) | "2.1 重低音": (342, 214) | "5.1 影院": (412, 214)
  // "左↔右交替校响": (278, 249) | dB slider thumb: (609, 299) -> (659, 299)
  let curX = 1161;
  let curY = 163;
  if (t < 3.5) {
    curX = interpolate(t, [1.5, 3.1], [860, 1161], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    curY = interpolate(t, [1.5, 3.1], [270, 163], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  } else if (t < 7.9) {
    curX = interpolate(t, [6.4, 7.5], [1161, 338], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    curY = interpolate(t, [6.4, 7.5], [163, 211], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  } else if (t < 10.7) {
    curX = interpolate(t, [9.3, 10.3], [338, 408], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    curY = 211;
  } else if (t < 12.4) {
    curX = interpolate(t, [11.2, 12.1], [408, 274], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    curY = interpolate(t, [11.2, 12.1], [211, 246], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  } else if (t < 12.8) {
    curX = interpolate(t, [12.4, 12.8], [274, 593], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    curY = interpolate(t, [12.4, 12.8], [246, 281], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  } else {
    curX = interpolate(t, [12.8, 14.8], [593, 641], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    curY = 281;
  }

  const caption =
    t < 3.2
      ? { badge: 'MODE 01 · 全屋音响模式', title: '走到客厅、厨房、阳台，全屋都是完整好声音' }
      : t < 7.6
        ? { badge: 'MODE 02 · 2.0 分体立体声', title: '左右声道独立拆开，两台手机秒变立体声对箱' }
        : t < 11.8
          ? { badge: '2.1 重低音 / 5.1 环绕影院', title: '电脑变澎湃低音炮，手机化身清亮卫星环绕箱' }
          : { badge: '粉红噪声 · 一拖校平响度', title: '不同手机音箱音量不均？听着测试音一拖就平' };

  const beat = 0.5 + 0.5 * Math.sin(t * Math.PI * (128 / 30));

  return (
    <SwissGridCanvas>
      <SceneFadeEnvelope durationInFrames={durationInFrames} fadeInFrames={10} fadeOutFrames={10}>
        {/* Floating Dynamic Benefit Header */}
        <div
          style={{
            position: 'absolute',
            top: isPortrait ? 112 : 82,
            left: isPortrait ? 48 : 64,
            right: isPortrait ? 48 : 64,
            zIndex: 20,
          }}
        >
          <SwissPill text={caption.badge} tone={t < 3.2 ? 'dark' : 'vermilion'} fontSize={isPortrait ? 18 : 14} />
          <h2 style={{ margin: '10px 0 0', fontSize: isPortrait ? 42 : 42, fontWeight: 900, letterSpacing: '-0.02em', color: COLORS.ink }}>
            {caption.title}
          </h2>
        </div>

        {/* 3D Camera-Driven Live Interactive Spatial Workbench inside clean clipped viewport */}
        <div
          style={{
            position: 'absolute',
            top: isPortrait ? 250 : 194,
            bottom: isPortrait ? 92 : 64,
            left: 0,
            right: 0,
            overflow: 'hidden',
          }}
        >
          <CameraRig
            camera={{ scale, x: camX, y: camY, rotateX: rotX, rotateY: rotY }}
            style={{ position: 'absolute', inset: 0 }}
          >
            <LiveDesktopUI
              pcChecked
              btChecked
              phonesConnected={3}
              broadcasting
              calibrated
              spatialMode={spatialMode}
              spatialPreset={spatialPreset}
              testingChannel={testingChannel}
              phone1Db={phone1Db}
              beat={beat}
              cursor={
                <SwissCursor
                  x={curX}
                  y={curY}
                  clickAtFrames={[Math.round(3.2 * fps), Math.round(7.6 * fps), Math.round(10.4 * fps), Math.round(12.2 * fps)]}
                  visible={t >= 1.4}
                />
              }
            />
          </CameraRig>
        </div>
      </SceneFadeEnvelope>
    </SwissGridCanvas>
  );
};
