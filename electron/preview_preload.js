const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('preview', {
    payload: () => ipcRenderer.invoke('target-preview-payload'),
    choose: (allowed) => ipcRenderer.send('target-preview-choice', Boolean(allowed)),
    rendered: () => ipcRenderer.send('target-preview-rendered'),
    failed: (reason) => ipcRenderer.send('target-preview-failed', String(reason || 'preview')),
});
