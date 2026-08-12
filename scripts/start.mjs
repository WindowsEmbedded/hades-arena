import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';

let electron = null;
let exited = false;

const pythonBin = existsSync('.venv/bin/python3') ? '.venv/bin/python3' : 'python3';
const server = spawn(pythonBin, ['server/main.py'], { stdio: ['inherit', 'pipe', 'inherit'] });

function launchElectron() {
  if (electron || exited) return;
  const bin = existsSync('node_modules/.bin/electron') ? 'node_modules/.bin/electron' : 'electron';
  electron = spawn(bin, ['.'], { stdio: 'inherit' });
  electron.on('exit', () => cleanup());
}

server.stdout.on('data', (chunk) => {
  process.stdout.write(chunk);
  if (!exited && chunk.toString().includes('READY')) {
    setTimeout(launchElectron, 300);
  }
});

server.on('exit', () => cleanup());

function cleanup() {
  if (exited) return;
  exited = true;
  try { server.kill('SIGTERM'); } catch {}
  try { if (electron) electron.kill('SIGTERM'); } catch {}
  process.exit(0);
}

process.on('SIGINT', cleanup);
process.on('SIGTERM', cleanup);
