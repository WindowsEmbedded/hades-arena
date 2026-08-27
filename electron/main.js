const { app, BrowserWindow, ipcMain, Menu } = require('electron');
const fs = require('fs');
const path = require('path');

let testCounter = 1;

function createWindow(query = {}) {
  const win = new BrowserWindow({
    width: 1280,
    height: 800,
    backgroundColor: '#0b1020',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  win.loadFile(path.join(__dirname, '..', 'index.html'), { query });
  return win;
}

app.whenReady().then(() => {
  Menu.setApplicationMenu(null); // no menu bar: Alt must reach the game page
  createWindow();
});

ipcMain.handle('save-loadout', async (_event, payload) => {
  const target = path.join(__dirname, '..', 'ai', 'loadout.json');
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.writeFileSync(target, JSON.stringify(payload, null, 2), 'utf8');
  return { ok: true, path: target };
});

ipcMain.on('open-test-window', (_event, opts) => {
  const name = (opts && opts.name) || `玩家${++testCounter}`;
  const weapon = (opts && opts.weapon) || '';
  createWindow({ autojoin: '1', name, weapon });
});

app.on('window-all-closed', () => {
  app.quit();
});
