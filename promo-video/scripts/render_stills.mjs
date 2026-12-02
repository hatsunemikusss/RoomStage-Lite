import fs from 'node:fs';
import path from 'node:path';
import { bundle } from '@remotion/bundler';
import { renderStill, selectComposition } from '@remotion/renderer';

const rootDir = path.resolve(import.meta.dirname, '..');
const outDir = path.join(rootDir, 'out', 'stills_v2');
fs.mkdirSync(outDir, { recursive: true });

const chromeCandidates = [
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
];
const browserExecutable = chromeCandidates.find((p) => fs.existsSync(p));

const frames = [
  { name: '01-hook', frame: 240 },
  { name: '02-reveal', frame: 560 },
  { name: '03a-join-check', frame: 960 },
  { name: '03b-join-qr', frame: 1240 },
  { name: '04-align-snap', frame: 2010 },
  { name: '05a-spatial-21', frame: 2740 },
  { name: '05b-spatial-db', frame: 3040 },
  { name: '06a-mobile-ctrl', frame: 3560 },
  { name: '06b-mobile-lock', frame: 3790 },
  { name: '07-outro', frame: 4260 },
];

console.log('Bundling Remotion v2 project...');
const serveUrl = await bundle({
  entryPoint: path.join(rootDir, 'src', 'index.ts'),
  publicDir: path.join(rootDir, 'public'),
});

for (const compId of ['RoomStagePromo16x9', 'RoomStagePromo9x16']) {
  const tag = compId.endsWith('16x9') ? '16x9' : '9x16';
  const composition = await selectComposition({
    serveUrl,
    id: compId,
    browserExecutable,
  });
  for (const item of frames) {
    const outFile = path.join(outDir, `${tag}-${item.name}.png`);
    await renderStill({
      composition,
      serveUrl,
      output: outFile,
      frame: item.frame,
      imageFormat: 'png',
      browserExecutable,
    });
    console.log(`Rendered ${tag}-${item.name}.png (frame ${item.frame})`);
  }
}
console.log('All v2 keyframes rendered!');
