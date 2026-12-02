import React from 'react';
import { AbsoluteFill, Audio, Sequence, staticFile, useCurrentFrame } from 'remotion';
import { SCENES } from './theme';
import { SwissChromeFrame } from './components/SwissPrimitives';
import { Scene01Hook } from './scenes/Scene01Hook';
import { Scene02Reveal } from './scenes/Scene02Reveal';
import { Scene03LiveJoin } from './scenes/Scene03LiveJoin';
import { Scene04LiveAlign } from './scenes/Scene04LiveAlign';
import { Scene05LiveSpatial } from './scenes/Scene05LiveSpatial';
import { Scene06LiveMobile } from './scenes/Scene06LiveMobile';
import { Scene07FastOutro } from './scenes/Scene07FastOutro';

export const PromoVideo: React.FC = () => {
  const frame = useCurrentFrame();
  const currentScene =
    SCENES.find((s) => frame >= s.from && frame < s.from + s.durationInFrames) ?? SCENES[SCENES.length - 1];

  const isOutroDarkFlash =
    currentScene.id === 'outro' &&
    frame - currentScene.from < 204 &&
    Math.floor(Math.max(0, (frame - currentScene.from) / 60 - 0.1) / 0.8) % 2 === 0;
  const isDark = currentScene.id === 'hook' || isOutroDarkFlash;

  return (
    <AbsoluteFill>
      <Audio src={staticFile('audio/soundtrack.wav')} />

      <Sequence from={SCENES[0].from} durationInFrames={SCENES[0].durationInFrames} name="01-Hook">
        <Scene01Hook durationInFrames={SCENES[0].durationInFrames} />
      </Sequence>

      <Sequence from={SCENES[1].from} durationInFrames={SCENES[1].durationInFrames} name="02-Reveal">
        <Scene02Reveal durationInFrames={SCENES[1].durationInFrames} />
      </Sequence>

      <Sequence from={SCENES[2].from} durationInFrames={SCENES[2].durationInFrames} name="03-LiveJoin">
        <Scene03LiveJoin durationInFrames={SCENES[2].durationInFrames} />
      </Sequence>

      <Sequence from={SCENES[3].from} durationInFrames={SCENES[3].durationInFrames} name="04-LiveAlign">
        <Scene04LiveAlign durationInFrames={SCENES[3].durationInFrames} />
      </Sequence>

      <Sequence from={SCENES[4].from} durationInFrames={SCENES[4].durationInFrames} name="05-LiveSpatial">
        <Scene05LiveSpatial durationInFrames={SCENES[4].durationInFrames} />
      </Sequence>

      <Sequence from={SCENES[5].from} durationInFrames={SCENES[5].durationInFrames} name="06-LiveMobile">
        <Scene06LiveMobile durationInFrames={SCENES[5].durationInFrames} />
      </Sequence>

      <Sequence from={SCENES[6].from} durationInFrames={SCENES[6].durationInFrames} name="07-Outro">
        <Scene07FastOutro durationInFrames={SCENES[6].durationInFrames} />
      </Sequence>

      <SwissChromeFrame
        sectionNum={currentScene.num}
        sectionLabel={currentScene.label}
        globalFrame={frame}
        dark={isDark}
      />
    </AbsoluteFill>
  );
};
