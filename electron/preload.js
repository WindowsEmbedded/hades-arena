const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('electronAPI', {
  openTestWindow: (name, weapon) => ipcRenderer.send('open-test-window', { name, weapon }),
  saveLoadout: (payload) => ipcRenderer.invoke('save-loadout', payload),
});
