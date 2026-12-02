import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, SPRING_CAMERA, SPRING_SNAPPY } from '../theme';
import { CameraRig, SwissCursor } from '../components/CameraRig';
import { LiveDesktopUI } from '../components/LiveDesktopUI';
import { SceneFadeEnvelope, SwissGridCanvas, SwissPill } from '../components/SwissPrimitives';

export const Scene03LiveJoin: React.FC<{ durationInFrames: number }> = ({ durationInFrames }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isPortrait = height > width;
  const t = frame / fps;

  // Interactive UI timeline (Scene starts at global 13.0s)
  // local 2.2s (f132): check PC speaker | 3.5s (f210): check Bluetooth | 5.2s: whip-pan to QR | 7.0s-8.8s: QR laser scan | 9.8s: phone 1 | 11.0s: phone 2
  const pcChecked = frame >= 132;
  const btChecked = frame >= 210;
  const phonesConnected = frame >= 660 ? 2 : frame >= 588 ? 1 : 0;
  const qrScanProgress = interpolate(t, [6.8, 8.6], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });

  // Dynamic 3D camera choreography!
  const camIntro = spring({ frame, fps, config: SPRING_CAMERA });
  const panToQr = spring({ frame: Math.max(0, frame - 310), fps, config: SPRING_CAMERA });
  const pullOut = spring({ frame: Math.max(0, frame - 540), fps, config: SPRING_CAMERA });

  const baseScale = isPortrait ? 0.78 : 1.05;
  const scale =
    baseScale +
    camIntro * (isPortrait ? 0.14 : 0.24) +
    panToQr * (isPortrait ? 0.16 : 0.18) -
    pullOut * (isPortrait ? 0.28 : 0.38);

  const camX =
    interpolate(camIntro, [0, 1], [60, isPortrait ? 180 : 210]) -
    panToQr * (isPortrait ? 430 : 510) +
    pullOut * (isPortrait ? 250 : 300);

  const camY =
    interpolate(camIntro, [0, 1], [80, isPortrait ? 40 : 40]) -
    panToQr * (isPortrait ? 10 : 15) +
    pullOut * (isPortrait ? -20 : 10);

  const rotY = interpolate(camIntro, [0, 1], [-8, -4]) + panToQr * 8 - pullOut * 4;
  const rotX = interpolate(camIntro, [0, 1], [6, 2.5]) - pullOut * 2.5;

  // Live cursor path inside 1280x780 desktop space
  const curX =
    frame < 132
      ? interpolate(frame, [40, 128], [460, 240], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
      : frame < 210
        ? interpolate(frame, [145, 206], [240, 240], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
        : interpolate(frame, [230, 340], [240, 880], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const curY =
    frame < 132
      ? interpolate(frame, [40, 128], [520, 405], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
      : frame < 210
        ? interpolate(frame, [145, 206], [405, 452], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
        : interpolate(frame, [230, 340], [452, 430], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });

  const phaseText =
    frame < 310
      ? { badge: 'STEP 01 · 多设备自由勾选', title: '电脑扬声器 + 蓝牙音箱，勾选即加入' }
      : frame < 550
        ? { badge: 'STEP 02 · 手机免装 App', title: '浏览器扫一扫，闲置手机秒变无线音箱' }
        : { badge: 'READY · 全屋设备瞬间集结', title: 'iPhone / Android / PC 全部同屏在线' };

  const beat = 0.5 + 0.5 * Math.sin(t * Math.PI * (128 / 30));

  return (
    <SwissGridCanvas>
      <SceneFadeEnvelope durationInFrames={durationInFrames} fadeInFrames={10} fadeOutFrames={10}>
        {/* Floating Kinetic Headline Banner */}
        <div
          style={{
            position: 'absolute',
            top: isPortrait ? 114 : 84,
            left: isPortrait ? 48 : 64,
            right: isPortrait ? 48 : 64,
            zIndex: 20,
            display: 'flex',
            flexDirection: isPortrait ? 'column' : 'row',
            alignItems: isPortrait ? 'flex-start' : 'center',
            justifyContent: 'space-between',
            gap: 12,
          }}
        >
          <div>
            <SwissPill text={phaseText.badge} tone="vermilion" fontSize={isPortrait ? 18 : 14} />
            <h2
              style={{
                margin: '10px 0 0',
                fontSize: isPortrait ? 44 : 42,
                fontWeight: 900,
                letterSpacing: '-0.02em',
                color: COLORS.ink,
              }}
            >
              {phaseText.title}
            </h2>
          </div>
          {!isPortrait && (
            <div
              style={{
                background: COLORS.surface,
                border: `1.5px solid ${COLORS.ink}`,
                padding: '10px 16px',
                fontFamily: FONTS.mono,
                fontSize: 15,
                fontWeight: 700,
              }}
            >
              自动检测 VB-CABLE · 告别本机回声
            </div>
          )}
        </div>

        {/* 3D Camera-Driven Live Desktop UI inside clean clipped editorial viewport */}
        <div
          style={{
            position: 'absolute',
            top: isPortrait ? 250 : 196,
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
              pcChecked={pcChecked}
              btChecked={btChecked}
              phonesConnected={phonesConnected}
              broadcasting={false}
              calibrated={false}
              spatialMode="whole_home"
              qrScanProgress={qrScanProgress}
              beat={beat}
              cursor={
                <SwissCursor
                  x={curX}
                  y={curY}
                  clickAtFrames={[132, 210]}
                  visible={frame >= 35 && frame < 520}
                />
              }
            />
          </CameraRig>
        </div>

        {/* Bottom floating phone-join celebration toast */}
        {phonesConnected > 0 && (
          <div
            style={{
              position: 'absolute',
              bottom: isPortrait ? 130 : 76,
              left: '50%',
              transform: `translateX(-50%) scale(${spring({ frame: Math.max(0, frame - 588), fps, config: SPRING_SNAPPY })})`,
              zIndex: 30,
              backgroundColor: COLORS.ok,
              color: '#fff',
              padding: isPortrait ? '16px 32px' : '12px 28px',
              fontFamily: FONTS.sans,
              fontSize: isPortrait ? 24 : 20,
              fontWeight: 800,
              boxShadow: '0 14px 36px rgba(21,128,61,0.32)',
              display: 'flex',
              alignItems: 'center',
              gap: 12,
              whiteSpace: 'nowrap',
            }}
          >
            <span>✓ 已接入 {phonesConnected} 台手机 + 2 台电脑音箱 · 无需下载任何 App</span>
          </div>
        )}
      </SceneFadeEnvelope>
    </SwissGridCanvas>
  );
};
