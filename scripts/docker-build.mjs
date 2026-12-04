#!/usr/bin/env node
// Run the project's Android, Linux, and Windows builds inside one Docker image.
// Usage: npm run docker:build -- <android|android-release|linux|windows|all>
//        npm run docker:build -- all --dry-run
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync } from 'node:fs';
import { dirname, isAbsolute, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const image = process.env.HADES_BUILD_IMAGE || 'hades-build-toolchain:latest';
const target = process.argv[2] || 'all';
const dryRun = process.argv.includes('--dry-run');

const commands = {
  android: 'npm run dist:android',
  'android-release': 'npm run dist:android:release',
  linux: 'npm run dist:linux && npm run dist:server',
  windows: 'npm run dist:win && npm run dist:server:win',
  all: 'npm run dist:all',
};

if (!commands[target]) {
  console.error('用法: npm run docker:build -- <android|android-release|linux|windows|all> [--dry-run]');
  process.exit(1);
}

function run(command, args, options = {}) {
  const printable = [command, ...args].map((value) => (
    /\s/.test(value) ? JSON.stringify(value) : value
  )).join(' ');
  console.log(`$ ${printable}`);
  if (dryRun) return;
  const result = spawnSync(command, args, {
    cwd: root,
    stdio: 'inherit',
    ...options,
  });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}

if (!dryRun) {
  const docker = spawnSync('docker', ['image', 'inspect', image], { stdio: 'ignore' });
  if (docker.status !== 0) {
    console.error(`找不到 Docker 镜像 ${image}。`);
    console.error('请先运行 npm run docker:toolchain，并确保 hades-android-builder:latest 已存在。');
    process.exit(1);
  }
}

const cacheRoot = join(root, 'build', 'docker-cache');
const cacheDirs = [
  'home', 'npm', 'gradle', 'electron', 'electron-builder', 'wine',
];
for (const name of cacheDirs) mkdirSync(join(cacheRoot, name), { recursive: true });

const uid = typeof process.getuid === 'function' ? process.getuid() : 1000;

const releaseSigningEnv = [];
if (target === 'android-release') {
  const signingNames = [
    'HADES_ANDROID_KEYSTORE_PASSWORD',
    'HADES_ANDROID_KEY_ALIAS',
    'HADES_ANDROID_KEY_PASSWORD',
  ];
  for (const name of signingNames) {
    if (process.env[name]) releaseSigningEnv.push('--env', name);
  }
  const keystore = process.env.HADES_ANDROID_KEYSTORE;
  if (keystore) {
    const hostPath = resolve(root, keystore);
    const relativeKeystore = relative(root, hostPath);
    if (relativeKeystore.startsWith('..') || isAbsolute(relativeKeystore)) {
      console.error('HADES_ANDROID_KEYSTORE 必须位于项目目录中，才能挂载进 Docker。');
      process.exit(1);
    }
    releaseSigningEnv.push(
      '--env',
      `HADES_ANDROID_KEYSTORE=/workspace/${relativeKeystore.replaceAll('\\', '/')}`,
    );
  }
}

const gid = typeof process.getgid === 'function' ? process.getgid() : 1000;
const dockerArgs = [
  'run', '--rm', '--init',
  '--user', `${uid}:${gid}`,
  '--shm-size=1g',
  '--env', 'HOME=/cache/home',
  '--env', 'XDG_RUNTIME_DIR=/tmp/hades-runtime',
  '--env', 'npm_config_cache=/cache/npm',
  '--env', 'GRADLE_USER_HOME=/cache/gradle',
  '--env', 'ELECTRON_CACHE=/cache/electron',
  '--env', 'ELECTRON_BUILDER_CACHE=/cache/electron-builder',
  '--env', 'WINEPREFIX=/cache/wine',
  '--env', 'WINEARCH=win64',
  '--env', 'WINEDEBUG=-all',
  '--env', 'WINEDLLOVERRIDES=mscoree,mshtml=',
  '--env', 'CSC_IDENTITY_AUTO_DISCOVERY=false',
  ...releaseSigningEnv,
  '--env', `ELECTRON_MIRROR=${process.env.ELECTRON_MIRROR || 'https://npmmirror.com/mirrors/electron/'}`,
  '--env', `ELECTRON_BUILDER_BINARIES_MIRROR=${process.env.ELECTRON_BUILDER_BINARIES_MIRROR || 'https://npmmirror.com/mirrors/electron-builder-binaries/'}`,
  '--volume', `${root}:/workspace`,
  '--volume', `${cacheRoot}:/cache`,
  '--workdir', '/workspace',
  image,
];

const needsWine = target === 'windows' || target === 'all';
if (needsWine && !existsSync(join(cacheRoot, 'wine', 'system.reg'))) {
  run('docker', [...dockerArgs, 'wineboot', '-u']);
}

run('docker', [
  ...dockerArgs,
  'bash', '-lc',
  `mkdir -p /tmp/hades-runtime && chmod 700 /tmp/hades-runtime && ${commands[target]}`,
]);
