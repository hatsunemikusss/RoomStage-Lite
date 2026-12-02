export const FPS = 60;
export const TOTAL_DURATION_S = 67;
export const TOTAL_FRAMES = TOTAL_DURATION_S * FPS; // 4020 frames

export const COLORS = {
  paper: '#f5f4f0',
  surface: '#ffffff',
  surfaceAlt: '#efeee9',
  ink: '#111111',
  ink2: '#4a4a46',
  ink3: '#787872',
  rule: '#d5d3cc',
  vermilion: '#e1261c',
  vermilionSoft: '#fdebe9',
  ok: '#15803d',
  okSoft: '#e8f5ec',
  warn: '#b45309',
  warnSoft: '#fef3e2',
} as const;

export const FONTS = {
  sans: '"Helvetica Neue", "Inter", "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif',
  mono: '"JetBrains Mono", "Cascadia Mono", "Consolas", ui-monospace, monospace',
} as const;

export const SPRING_SNAPPY = {
  damping: 18,
  stiffness: 280,
  mass: 0.75,
} as const;

export const SPRING_CRISP = {
  damping: 22,
  stiffness: 240,
  mass: 0.85,
} as const;

export const SPRING_CAMERA = {
  damping: 26,
  stiffness: 110,
  mass: 1.0,
} as const;

export interface SceneTiming {
  id: string;
  num: string;
  label: string;
  startSec: number;
  durationSec: number;
  from: number;
  durationInFrames: number;
}

const RAW_SCENES: Array<{ id: string; num: string; label: string; startSec: number; durationSec: number }> = [
  { id: 'reveal', num: '01', label: 'ROOMSTAGE LITE', startSec: 0, durationSec: 6 },
  { id: 'join', num: '02', label: 'SCAN & CONNECT IN SECONDS', startSec: 6, durationSec: 13 },
  { id: 'align', num: '03', label: 'ONE-CLICK ACOUSTIC ALIGN', startSec: 19, durationSec: 11 },
  { id: 'spatial', num: '04', label: 'WHOLE-HOME ↔ SPATIAL STEREO', startSec: 30, durationSec: 16 },
  { id: 'mobile', num: '05', label: 'POCKET REMOTE & KEEP-ALIVE', startSec: 46, durationSec: 12 },
  { id: 'outro', num: '06', label: 'FREE & OPEN SOURCE', startSec: 58, durationSec: 9 },
];

export const SCENES: SceneTiming[] = RAW_SCENES.map((s) => ({
  ...s,
  from: s.startSec * FPS,
  durationInFrames: s.durationSec * FPS,
}));
