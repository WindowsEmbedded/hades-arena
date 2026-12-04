import assert from 'node:assert/strict';
import test from 'node:test';
import {
  checkForUpdate,
  compareReleaseVersions,
  isTrustedReleasePageUrl,
  selectReleaseAsset,
} from '../out/update.js';
import { createAndroidUpdatePlugin } from '../out/update-ui.js';

function releaseResponse(overrides = {}) {
  const payload = {
    tag_name: '2026.2-1',
    name: 'Hades Arena 2026.2-1',
    body: '- 新内容\n- 修复问题',
    html_url: 'https://github.com/WindowsEmbedded/hades-arena/releases/tag/2026.2-1',
    assets: [
      {
        name: 'hades-arena-client-win.exe',
        browser_download_url: 'https://github.com/WindowsEmbedded/hades-arena/releases/download/2026.2-1/hades-arena-client-win.exe',
        size: 1234,
      },
      {
        name: 'hades-arena-client-linux.AppImage',
        browser_download_url: 'https://github.com/WindowsEmbedded/hades-arena/releases/download/2026.2-1/hades-arena-client-linux.AppImage',
        size: 2345,
      },
      {
        name: 'hades-arena-android.apk',
        browser_download_url: 'https://github.com/WindowsEmbedded/hades-arena/releases/download/2026.2-1/hades-arena-android.apk',
        size: 3456,
      },
    ],
    ...overrides,
  };
  return new Response(JSON.stringify(payload), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

test('compares project and conventional release versions', () => {
  assert.equal(compareReleaseVersions('2026.1-2', '2026.1-1'), 1);
  assert.equal(compareReleaseVersions('v2026.2-1', '2026.1-9'), 1);
  assert.equal(compareReleaseVersions('2026.1.1', '2026.1-1'), 0);
  assert.equal(compareReleaseVersions('2025.9-9', '2026.1-1'), -1);
  assert.equal(compareReleaseVersions('not-a-version', '2026.1-1'), null);
});

test('selects exact platform assets', () => {
  const assets = [
    { name: 'hades-arena-client-win.exe', url: 'https://example.invalid/a', size: 1 },
    { name: 'hades-arena-client-linux.AppImage', url: 'https://example.invalid/b', size: 2 },
    { name: 'hades-arena-android.apk', url: 'https://example.invalid/c', size: 3 },
  ];
  assert.equal(selectReleaseAsset(assets, 'win32')?.name, assets[0].name);
  assert.equal(selectReleaseAsset(assets, 'linux')?.name, assets[1].name);
  assert.equal(selectReleaseAsset(assets, 'android')?.name, assets[2].name);
});

test('uses a unique extension match when the preferred asset name changes', () => {
  const exe = { name: 'custom-build.EXE', url: 'https://example.invalid/exe', size: 1 };
  assert.deepEqual(selectReleaseAsset([exe], 'win32'), exe);
});

test('does not guess between multiple platform assets', () => {
  const assets = [
    { name: 'one.apk', url: 'https://example.invalid/1', size: 1 },
    { name: 'two.apk', url: 'https://example.invalid/2', size: 2 },
  ];
  assert.equal(selectReleaseAsset(assets, 'android'), null);
});

test('returns available for a newer latest release', async () => {
  const result = await checkForUpdate({
    currentVersion: '2026.1-1',
    platform: 'linux',
    fetchImpl: async () => releaseResponse(),
  });
  assert.equal(result.status, 'available');
  assert.equal(result.release.version, '2026.2-1');
  assert.equal(result.release.notes, '- 新内容\n- 修复问题');
  assert.equal(result.release.asset.name, 'hades-arena-client-linux.AppImage');
});

test('returns up-to-date for the same or an older release', async () => {
  const same = await checkForUpdate({
    currentVersion: '2026.2-1',
    platform: 'win32',
    fetchImpl: async () => releaseResponse(),
  });
  assert.equal(same.status, 'up-to-date');

  const newerClient = await checkForUpdate({
    currentVersion: '2026.3-1',
    platform: 'android',
    fetchImpl: async () => releaseResponse(),
  });
  assert.equal(newerClient.status, 'up-to-date');
});

test('distinguishes no releases from network errors', async () => {
  const none = await checkForUpdate({
    currentVersion: '2026.1-1',
    platform: 'win32',
    fetchImpl: async () => new Response('', { status: 404 }),
  });
  assert.equal(none.status, 'no-release');

  const failed = await checkForUpdate({
    currentVersion: '2026.1-1',
    platform: 'win32',
    fetchImpl: async () => new Response('', { status: 503 }),
  });
  assert.equal(failed.status, 'error');
  assert.match(failed.message, /HTTP 503/);
});

test('rejects malformed or untrusted release metadata', async () => {
  const malformed = await checkForUpdate({
    currentVersion: '2026.1-1',
    platform: 'win32',
    fetchImpl: async () => releaseResponse({ tag_name: 'latest' }),
  });
  assert.equal(malformed.status, 'error');

  const untrusted = await checkForUpdate({
    currentVersion: '2026.1-1',
    platform: 'win32',

    fetchImpl: async () => releaseResponse({
      html_url: 'https://example.com/evil/releases/tag/2026.2-1',
    }),
  });
  assert.equal(untrusted.status, 'error');
});

test('validates trusted GitHub Release page URLs', () => {
  assert.equal(isTrustedReleasePageUrl(
    'https://github.com/WindowsEmbedded/hades-arena/releases/tag/2026.2-1',
  ), true);
  assert.equal(isTrustedReleasePageUrl(
    'http://github.com/WindowsEmbedded/hades-arena/releases/tag/x',
  ), false);
  assert.equal(isTrustedReleasePageUrl(
    'https://example.com/WindowsEmbedded/hades-arena/releases/tag/x',
  ), false);
});

test('adapts direct Capacitor native bridge for Android updates', async () => {
  const calls = [];
  let progressListener;
  let removed = false;
  const plugin = createAndroidUpdatePlugin({
    getPlatform: () => 'android',
    nativePromise: async (pluginName, methodName, options) => {
      calls.push({ pluginName, methodName, options });
      return { status: 'started' };
    },
    addListener: (pluginName, eventName, callback) => {
      assert.equal(pluginName, 'HadesUpdater');
      assert.equal(eventName, 'downloadProgress');
      progressListener = callback;
      return {
        remove: async () => {
          removed = true;
        },
      };
    },
  });
  assert.ok(plugin);

  const result = await plugin.downloadAndInstall({
    url: 'https://github.com/WindowsEmbedded/hades-arena/releases/download/v/hades-arena-android.apk',
    fileName: 'hades-arena-android.apk',
    expectedBytes: 123,
  });
  assert.deepEqual(result, { status: 'started' });
  assert.equal(calls[0].methodName, 'downloadAndInstall');

  const listener = await plugin.addListener('downloadProgress', () => {});
  assert.equal(typeof progressListener, 'function');
  await listener.remove();
  assert.equal(removed, true);
});
