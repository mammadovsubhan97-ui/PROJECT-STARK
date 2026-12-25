const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('jarvisLab', {
    onCadControl: (callback) => {
        if (typeof callback !== 'function') {
            return () => {};
        }
        const listener = (_event, payload) => callback(payload || {});
        ipcRenderer.on('lab-cad-control', listener);
        return () => ipcRenderer.removeListener('lab-cad-control', listener);
    },
    onPresentation: (callback) => {
        if (typeof callback !== 'function') {
            return () => {};
        }
        const listener = (_event, payload) => callback(payload || {});
        ipcRenderer.on('lab-presentation', listener);
        return () => ipcRenderer.removeListener('lab-presentation', listener);
    },
    onWorkstationState: (callback) => {
        if (typeof callback !== 'function') {
            return () => {};
        }
        const listener = (_event, payload) => callback(payload || {});
        ipcRenderer.on('workstation-state', listener);
        return () => ipcRenderer.removeListener('workstation-state', listener);
    },
    closeLab: () => ipcRenderer.invoke('lab-close'),
    togglePresentation: () => ipcRenderer.invoke('lab-presentation-toggle'),
    toggleFullscreen: () => ipcRenderer.invoke('lab-fullscreen'),
});
