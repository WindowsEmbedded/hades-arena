const {
  app, BrowserWindow, ipcMain, net, shell,
} = require('electron');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const fsp = fs.promises;
const os = require('node:os');
const path = require('node:path');
const { launchWindowsPortable } = require('./windows-portable-updater');
const { pathToFileURL } = require('node:url');

let latestAvailable = null;
let checkPromise = null;
let installing = false;

function currentVersion() {
  try {
    return fs.readFileSync(path.join(__dirname, '..', 'VERSION'), 'utf8').trim();
  } catch {
    return app.getVersion();
  }
}

function updatePlatform() {
  if (process.platform === 'win32') return 'win32';
  if (process.platform === 'linux') return 'linux';
  return null;
}

async function loadUpdateModule() {
  const modulePath = path.join(__dirname, '..', 'out', 'update.js');
  return import(pathToFileURL(modulePath).href);
}

function broadcastProgress(progress) {
  for (const window of BrowserWindow.getAllWindows()) {
    if (!window.isDestroyed()) {
      window.webContents.send('updates:progress', progress);
    }
  }
}

async function checkForUpdates() {
  if (checkPromise) return checkPromise;
  checkPromise = (async () => {
    const platform = updatePlatform();
    if (!platform) {
      return {
        status: 'error',
        currentVersion: currentVersion(),
        message: '当前平台不支持客户端自动更新',
      };
    }
    const updater = await loadUpdateModule();
    const result = await updater.checkForUpdate({
      currentVersion: currentVersion(),
      platform,
      fetchImpl: net.fetch,
    });
    latestAvailable = result.status === 'available' ? result : null;
    return result;
  })().finally(() => {
    checkPromise = null;
  });
  return checkPromise;
}

async function downloadReleaseAsset(asset) {
  const directory = await fsp.mkdtemp(path.join(os.tmpdir(), 'hades-arena-update-'));
  const fileName = path.basename(asset.name);
  const destination = path.join(directory, fileName);

  let handle = null;
  try {
    const response = await net.fetch(asset.url, {
      headers: { Accept: 'application/octet-stream' },
      redirect: 'follow',
    });
    if (!response.ok || !response.body) {
      throw new Error(`下载更新失败（HTTP ${response.status}）`);
    }

    const contentLength = Number(response.headers.get('content-length') || 0);
    const total = asset.size > 0 ? asset.size : contentLength;
    let received = 0;
    handle = await fsp.open(destination, 'w');
    const reader = response.body.getReader();
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      if (value) {
        await handle.write(Buffer.from(value));
        received += value.byteLength;
        broadcastProgress({
          phase: 'downloading',
          received,
          total,
          percent: total > 0 ? Math.min(100, received / total * 100) : undefined,
        });
      }
    }
    await handle.close();
    handle = null;

    if (total > 0 && received !== total) {
      throw new Error(`下载文件大小不匹配：预期 ${total} 字节，实际 ${received} 字节`);
    }
    return { destination, directory };
  } catch (error) {
    if (handle) await handle.close().catch(() => {});
    await fsp.rm(directory, { recursive: true, force: true }).catch(() => {});
    throw error;
  }
}

async function launchFile(file) {
  const child = spawn(file, [], {
    detached: true,
    stdio: 'ignore',
    env: process.env,
  });
  await new Promise((resolve, reject) => {
    child.once('spawn', resolve);
    child.once('error', reject);
  });
  child.unref();
}

async function launchLinuxAppImage(downloadedFile) {
  let launchPath = downloadedFile;
  const currentAppImage = process.env.APPIMAGE;

  if (currentAppImage) {
    const currentPath = path.resolve(currentAppImage);
    const replacement = path.join(
      path.dirname(currentPath),
      `.${path.basename(currentPath)}.update-${process.pid}`,
    );
    try {
      await fsp.copyFile(downloadedFile, replacement);
      await fsp.chmod(replacement, 0o755);
      await fsp.rename(replacement, currentPath);
      launchPath = currentPath;
    } catch (error) {
      await fsp.rm(replacement, { force: true }).catch(() => {});
      console.warn('无法替换当前 AppImage，将启动下载的新文件:', error);
    }
  }

  await fsp.chmod(launchPath, 0o755);
  await launchFile(launchPath);
}

async function installUpdate() {
  if (installing) {
    return { status: 'error', message: '更新正在下载或安装中' };
  }
  if (!latestAvailable || !latestAvailable.release.asset) {
    return { status: 'error', message: '当前 Release 没有可用的客户端安装包' };
  }

  installing = true;
  try {
    broadcastProgress({
      phase: 'downloading',
      received: 0,
      total: latestAvailable.release.asset.size,
      percent: 0,
    });
    const { destination } = await downloadReleaseAsset(latestAvailable.release.asset);
    broadcastProgress({ phase: 'installing' });

    if (process.platform === 'win32') {
      await launchWindowsPortable(destination, process.pid);
    } else if (process.platform === 'linux') {
      await launchLinuxAppImage(destination);
    } else {
      throw new Error('当前平台不支持客户端自动更新');
    }

    broadcastProgress({ phase: 'complete' });
    setTimeout(() => app.quit(), 350);
    return { status: 'started' };
  } catch (error) {
    const message = error instanceof Error ? error.message : '下载或启动更新失败';
    broadcastProgress({ phase: 'error', message });
    return { status: 'error', message };
  } finally {
    installing = false;
  }
}

async function openReleasePage() {
  const updater = await loadUpdateModule();
  const candidate = latestAvailable?.release.pageUrl || updater.GITHUB_REPOSITORY_URL;
  const pageUrl = updater.isTrustedReleasePageUrl(candidate)
    ? candidate
    : `${updater.GITHUB_REPOSITORY_URL}/releases`;
  await shell.openExternal(pageUrl);
}

function registerUpdateHandlers() {
  ipcMain.handle('updates:check', () => checkForUpdates());
  ipcMain.handle('updates:install', () => installUpdate());
  ipcMain.handle('updates:open-release', () => openReleasePage());
}

module.exports = { registerUpdateHandlers };
