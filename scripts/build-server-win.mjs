#!/usr/bin/env node
// Build the Windows server executable (hades-arena-server.exe) via wine,
// using a cached Windows embeddable Python + PyInstaller.
// Prerequisites: wine installed. Network is used on the first run only.
// Usage: npm run dist:server:win
import { execSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const PY_VER = process.env.WINPY_VER || '3.12.10';
const pyDir = join(root, 'build', 'winpython');
const pyName = 'python.exe'; // the embeddable package ships python.exe
const pyExe = process.env.WINPY_EXE || join(pyDir, pyName);
const zipUrl = `https://www.python.org/ftp/python/${PY_VER}/python-${PY_VER}-embed-amd64.zip`;

// Convert a Linux path to a wine (Windows) path, e.g. Z:\home\...\python312.exe
function winePath(p) {
  return execSync(`winepath -w ${JSON.stringify(p)}`, { encoding: 'utf8' }).trim();
}
function wine(cmd, cwd = root) {
  return execSync(`wine ${cmd}`, { cwd, stdio: 'inherit' });
}

console.log('==> 检查 wine');
try { execSync('wine --version', { stdio: 'ignore' }); } catch {
  console.error('未找到 wine，请先安装 wine（例如 apt install wine）。');
  process.exit(1);
}

const pipReady = existsSync(join(pyDir, 'Lib', 'site-packages', 'pip'));
if (!existsSync(pyExe) || !pipReady) {
  console.log(`==> 准备 Windows 嵌入式 Python ${PY_VER}（首次运行会下载）`);
  mkdirSync(pyDir, { recursive: true });
  const zip = join(pyDir, 'python.zip');
  execSync(`curl -L --fail -o ${JSON.stringify(zip)} ${JSON.stringify(zipUrl)}`, { stdio: 'inherit' });
  execSync(`unzip -o -q ${JSON.stringify(zip)} -d ${JSON.stringify(pyDir)}`);
  // enable site-packages so pip-installed packages are importable
  const pth = join(pyDir, `python${PY_VER.split('.')[0]}${PY_VER.split('.')[1]}._pth`);
  const pthText = readFileSync(pth, 'utf8');
  if (!/^import site/m.test(pthText)) {
    writeFileSync(pth, pthText.replace(/^#import site/m, 'import site'), 'utf8');
  }
  const getPip = join(pyDir, 'get-pip.py');
  execSync(`curl -L --fail -o ${JSON.stringify(getPip)} https://bootstrap.pypa.io/get-pip.py`, { stdio: 'inherit' });
  console.log('==> 安装 pip');
  wine(`${pyName} get-pip.py`, pyDir);
  console.log('==> 安装 pyinstaller + websockets');
  wine(`${pyName} -m pip install --no-warn-script-location pyinstaller websockets`, pyDir);
}

console.log('==> 构建 Windows 服务端 (PyInstaller under wine)');
wine(`${JSON.stringify(winePath(pyExe))} -m PyInstaller packaging/hades-server.spec --distpath dist/server --workpath build/pyinstaller-win --noconfirm`);

const exe = join(root, 'dist', 'server', 'hades-arena-server.exe');
if (!existsSync(exe)) {
  console.error('构建失败：未找到 dist/server/hades-arena-server.exe');
  process.exit(1);
}
console.log('==> Windows 服务端已生成:');
console.log('   ', exe);
