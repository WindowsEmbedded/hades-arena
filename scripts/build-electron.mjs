#!/usr/bin/env node
// Build an Electron client while injecting VERSION into packaged app metadata.
// Usage: node scripts/build-electron.mjs <linux|win>
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const target = process.argv[2];
const version = readFileSync(join(root, 'VERSION'), 'utf8').trim();

if (target !== 'linux' && target !== 'win') {
  throw new Error('用法: node scripts/build-electron.mjs <linux|win>');
}
if (!/^v?\d+\.\d+(?:[.-]\d+)?$/.test(version)) {
  throw new Error(`VERSION 格式无效：${version}`);
}

const builder = join(
  root,
  'node_modules',
  '.bin',
  process.platform === 'win32' ? 'electron-builder.cmd' : 'electron-builder',
);
const platformArgs = target === 'linux' ? ['--linux', 'AppImage'] : ['--win', 'portable'];
const output = target === 'linux' ? 'dist/client-linux' : 'dist/client-win';
const result = spawnSync(builder, [
  ...platformArgs,
  '--publish', 'never',
  `--config.extraMetadata.version=${version}`,
  `--config.directories.output=${output}`,
], {
  cwd: root,
  stdio: 'inherit',
});

if (result.error) throw result.error;
process.exit(result.status ?? 1);
