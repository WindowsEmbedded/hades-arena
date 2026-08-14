#!/usr/bin/env node
// Generate app icons (img/icon-192.png, img/icon-512.png, build/icon.png,
// build/icon.ico) from img/Mod_AlphaShield_Icon.png when they are missing.
// Requires ImageMagick (magick or convert).
import { execSync } from 'node:child_process';
import { existsSync, mkdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const src = join(root, 'img', 'Mod_AlphaShield_Icon.png');
const tool = (() => {
  for (const t of ['magick', 'convert']) {
    try { execSync(`${t} -version`, { stdio: 'ignore' }); return t; } catch { /* next */ }
  }
  return null;
})();
if (!tool) {
  console.error('未找到 ImageMagick（magick/convert），无法生成图标。');
  process.exit(1);
}

const sizes = [
  { out: join(root, 'img', 'icon-512.png'), size: 512, fit: 300 },
  { out: join(root, 'img', 'icon-192.png'), size: 192, fit: 110 },
  { out: join(root, 'build', 'icon.png'), size: 512, fit: 300 },
];
for (const { out, size, fit } of sizes) {
  if (existsSync(out)) continue;
  mkdirSync(join(out, '..'), { recursive: true });
  execSync(`${tool} ${src} -resize ${fit}x${fit} -background none -gravity center ` +
           `-extent ${size}x${size} -background '#0b1020' -flatten ${JSON.stringify(out)}`,
           { stdio: 'inherit' });
  console.log('生成图标:', out);
}
const ico = join(root, 'build', 'icon.ico');
if (!existsSync(ico)) {
  mkdirSync(join(ico, '..'), { recursive: true });
  execSync(`${tool} ${join(root, 'img', 'icon-512.png')} ` +
           `-define icon:auto-resize=256,128,64,48,32,16 ${JSON.stringify(ico)}`,
           { stdio: 'inherit' });
  console.log('生成图标:', ico);
}
