const { contextBridge, ipcRenderer } = require('electron');

// The page receives only these calls. It never receives ipcRenderer,
// shell, or the backend authentication secret.
contextBridge.exposeInMainWorld('jarvis', {
    minimize: () => ipcRenderer.send('window-minimize'),
    maximize: () => ipcRenderer.send('window-maximize'),
    close: () => ipcRenderer.send('window-close'),
    listDisplays: () => ipcRenderer.invoke('display-list'),
    moveToDisplay: (displayId) => ipcRenderer.invoke('window-move-display', displayId),
    toggleFullscreen: () => ipcRenderer.invoke('window-fullscreen'),
    setWorkstation: (payload) => ipcRenderer.invoke('workstation-set', payload || {}),
    getWorkstation: () => ipcRenderer.invoke('workstation-get'),
    openLabDisplay: () => ipcRenderer.invoke('lab-open'),
    closeLabDisplay: () => ipcRenderer.invoke('lab-close'),
    sendLabControl: (payload) => ipcRenderer.invoke('lab-control', payload || {}),
    onWorkstationState: (callback) => {
        if (typeof callback !== 'function') {
            return () => {};
        }
        const listener = (_event, payload) => callback(payload || {});
        ipcRenderer.on('workstation-state', listener);
        return () => ipcRenderer.removeListener('workstation-state', listener);
    },
    onFullscreen: (callback) => {
        if (typeof callback !== 'function') {
            return () => {};
        }
        const listener = (_event, payload) => callback(payload || {});
        ipcRenderer.on('window-fullscreen-state', listener);
        return () => ipcRenderer.removeListener('window-fullscreen-state', listener);
    },
    onContentBounds: (callback) => {
        if (typeof callback !== 'function') {
            return () => {};
        }
        const listener = (_event, payload) => callback(payload || {});
        ipcRenderer.on('window-content-bounds', listener);
        return () => ipcRenderer.removeListener('window-content-bounds', listener);
    },
    openPrinter: (url) => ipcRenderer.invoke('open-printer', url),
    grantScreen: () => ipcRenderer.invoke('screen-grant'),
    revokeScreen: () => ipcRenderer.invoke('screen-revoke'),
    listScreens: () => ipcRenderer.invoke('screen-list'),
    setScreenTarget: (targetId) => ipcRenderer.invoke('screen-target', targetId),
    captureScreen: (hint) => ipcRenderer.invoke('screen-capture', hint || ''),
    grantControl: () => ipcRenderer.invoke('control-grant'),
    revokeControl: () => ipcRenderer.invoke('control-revoke'),
    grantBlender: () => ipcRenderer.invoke('blender-grant'),
    revokeBlender: () => ipcRenderer.invoke('blender-revoke'),
    grantPrint: () => ipcRenderer.invoke('print-grant'),
    revokePrint: () => ipcRenderer.invoke('print-revoke'),
    grantCode: () => ipcRenderer.invoke('code-grant'),
    revokeCode: () => ipcRenderer.invoke('code-revoke'),
    grantCodeWrite: () => ipcRenderer.invoke('code-write-grant'),
    revokeCodeWrite: () => ipcRenderer.invoke('code-write-revoke'),
    grantCodeRun: () => ipcRenderer.invoke('code-run-grant'),
    revokeCodeRun: () => ipcRenderer.invoke('code-run-revoke'),
    pickCodeProject: () => ipcRenderer.invoke('code-pick-folder'),
    grantPrinterConnect: () => ipcRenderer.invoke('printer-connect-grant'),
    grantPrintStart: () => ipcRenderer.invoke('print-start-grant'),
    openBambuConnectImport: (payload) => ipcRenderer.invoke('bambu-connect-import', payload || {}),
    openBambuConnect: () => ipcRenderer.invoke('bambu-connect-open'),
    performLaunch: (request) => ipcRenderer.invoke('control-launch', request || {}),
    grantInput: () => ipcRenderer.invoke('input-grant'),
    revokeInput: () => ipcRenderer.invoke('input-revoke'),
    cancelInput: () => ipcRenderer.invoke('input-cancel'),
    performInput: (request) => ipcRenderer.invoke('input-act', request || {}),
    performVisual: (request) => ipcRenderer.invoke('visual-act', request || {}),
    openPublicPage: (url) => ipcRenderer.invoke('open-public-page', url || ''),
});
