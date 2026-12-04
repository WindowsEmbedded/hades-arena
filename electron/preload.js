const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('electronAPI', {
  openTestWindow: (name, weapon) => ipcRenderer.send('open-test-window', { name, weapon }),
  update: {
    supported: process.platform === 'win32' || process.platform === 'linux',
    check: () => ipcRenderer.invoke('updates:check'),
    install: () => ipcRenderer.invoke('updates:install'),
    openReleasePage: () => ipcRenderer.invoke('updates:open-release'),
    onProgress: (callback) => {
      const listener = (_event, progress) => callback(progress);
      ipcRenderer.on('updates:progress', listener);
    },
  },
});
