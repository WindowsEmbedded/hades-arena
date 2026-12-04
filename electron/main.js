const { app, BrowserWindow, ipcMain, Menu } = require('electron');
const path = require('path');
const { registerUpdateHandlers } = require('./update-manager');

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
  registerUpdateHandlers();
  createWindow();
});

ipcMain.on('open-test-window', (_event, opts) => {
  const name = (opts && opts.name) || `玩家${++testCounter}`;
  const weapon = (opts && opts.weapon) || '';
  createWindow({ autojoin: '1', name, weapon });
});

app.on('window-all-closed', () => {
  app.quit();
});
