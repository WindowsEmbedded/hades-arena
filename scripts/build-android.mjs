#!/usr/bin/env node
// Build the Android APK via Capacitor.
// Prerequisites: Node.js, JDK 17+, Android SDK (ANDROID_HOME or ~/Android/Sdk).
// Usage: npm run dist:android
import { execSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const run = (cmd, opts = {}) => execSync(cmd, { cwd: root, stdio: 'inherit', ...opts });

function has(cmd) {
  try { execSync(`${cmd} --version`, { stdio: 'ignore' }); return true; } catch { return false; }
}

console.log('==> 检查依赖');
if (!has('java')) {
  console.error('缺少 JDK：请安装 JDK 17+（例如 apt install openjdk-17-jdk）后重试。');
  process.exit(1);
}
if (!process.env.ANDROID_HOME && !existsSync(join(process.env.HOME || '', 'Android/Sdk'))) {
  console.error('缺少 Android SDK：请安装 Android Studio 并设置 ANDROID_HOME 后重试。');
  process.exit(1);
}
const caps = ['@capacitor/core', '@capacitor/cli', '@capacitor/android'];
let need = caps.filter((c) => {
  try { require.resolve(c, { paths: [root] }); return false; } catch { return true; }
});
if (need.length) {
  console.log('==> 安装 Capacitor 依赖:', need.join(' '));
  run(`npm install -D ${need.join(' ')}`);
}

console.log('==> 构建前端 (npm run build)');
run('npm run build');

if (!existsSync(join(root, 'android'))) {
  console.log('==> 生成 Android 工程 (cap add android)');
  run('npx cap add android');
} else {
  console.log('==> 同步前端到 Android 工程 (cap sync)');
  run('npx cap sync android');
}

console.log('==> 构建 APK (gradlew assembleDebug)');
run(join('android', process.platform === 'win32' ? 'gradlew.bat' : 'gradlew') + ' assembleDebug', { cwd: join(root, 'android') });

const apk = join(root, 'android', 'app', 'build', 'outputs', 'apk', 'debug', 'app-debug.apk');
console.log('==> APK 已生成:');
console.log('   ', apk);
