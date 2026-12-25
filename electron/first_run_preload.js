const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('jarvisFirstRun', {
    submit: (key) => ipcRenderer.invoke('first-run-gemini-key', key),
    cancel: () => ipcRenderer.invoke('first-run-gemini-cancel'),
});
