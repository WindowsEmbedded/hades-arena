#!/usr/bin/env node
// Build every desktop/mobile client and server artifact in one run.
// Usage: npm run dist:all
// Dry run: npm run dist:all -- --dry-run
import { spawnSync } from 'node:child_process';
import {
  copyFileSync, existsSync, mkdirSync, readdirSync, statSync,
} from 'node:fs';
import { basename, dirname, extname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const dryRun = process.argv.includes('--dry-run');
const npm = process.platform === 'win32' ? 'npm.cmd' : 'npm';

const steps = [
  { label: 'Electron 客户端（Windows EXE）', script: 'dist:win' },
  { label: 'Electron 客户端（Linux AppImage/ELF）', script: 'dist:linux' },
  { label: 'Android 客户端（APK）', script: 'dist:android' },
  { label: 'Python 服务端（Linux ELF）', script: 'dist:server' },
  { label: 'Python 服务端（Windows EXE，Wine）', script: 'dist:server:win' },
];

function run(script) {
  const args = ['run', script];
  console.log(`\n==> ${script}`);
  if (dryRun) {
    console.log(`    ${npm} ${args.join(' ')}`);
    return;
  }
  const result = spawnSync(npm, args, {
    cwd: root,
    stdio: 'inherit',
    env: process.env,
  });
  if (result.error) throw result.error;
  if (result.status !== 0) {
    throw new Error(`npm run ${script} 失败，退出码 ${result.status ?? 'unknown'}`);
  }
}

function findArtifact(directory, extension) {
  if (!existsSync(directory)) return null;
  const direct = readdirSync(directory)
    .map((name) => join(directory, name))
    .filter((path) => statSync(path).isFile() && extname(path).toLowerCase() === extension)
    .sort((a, b) => statSync(b).size - statSync(a).size);
  if (direct.length > 0) return direct[0];
  for (const name of readdirSync(directory)) {
    const path = join(directory, name);
    if (!statSync(path).isDirectory()) continue;
    const nested = findArtifact(path, extension);
    if (nested) return nested;
  }
  return null;
}

function collect(source, targetName) {
  if (!source || !existsSync(source)) {
    throw new Error(`未找到构建产物，期望文件后缀/路径：${source || targetName}`);
  }
  const releaseDir = join(root, 'dist', 'release');
  mkdirSync(releaseDir, { recursive: true });
  const target = join(releaseDir, targetName);
  copyFileSync(source, target);
  console.log(`${basename(source)} -> ${target}`);
}

for (const step of steps) {
  console.log(`\n=== ${step.label} ===`);
  run(step.script);
}

if (dryRun) {
  console.log('\n==> 聚合产物将写入 dist/release:');
  for (const name of [
    'hades-arena-client-win.exe',
    'hades-arena-client-linux.AppImage',
    'hades-arena-android.apk',
    'hades-arena-server-linux',
    'hades-arena-server-win.exe',
  ]) console.log(`    ${name}`);
  process.exit(0);
}

const artifacts = [
  [findArtifact(join(root, 'dist', 'client-win'), '.exe'), 'hades-arena-client-win.exe'],
  [findArtifact(join(root, 'dist', 'client-linux'), '.appimage'), 'hades-arena-client-linux.AppImage'],
  [join(root, 'android', 'app', 'build', 'outputs', 'apk', 'debug', 'app-debug.apk'), 'hades-arena-android.apk'],
  [join(root, 'dist', 'server', 'hades-arena-server'), 'hades-arena-server-linux'],
  [join(root, 'dist', 'server', 'hades-arena-server.exe'), 'hades-arena-server-win.exe'],
];

console.log('\n=== 汇总最终产物 ===');
for (const [source, targetName] of artifacts) collect(source, targetName);
console.log(`\n全部构建完成：${join(root, 'dist', 'release')}`);
