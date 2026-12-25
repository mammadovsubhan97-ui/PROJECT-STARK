const { BrowserWindow, ipcMain, nativeImage } = require('electron');
const path = require('path');

const RENDER_MS = 8000;
const DECISION_MS = 90000;

function screenshotIsBlank(base64) {
    let image;
    try {
        image = nativeImage.createFromBuffer(Buffer.from(String(base64 || ''), 'base64'));
    } catch (err) {
        return true;
    }
    if (image.isEmpty()) {
        return true;
    }
    const { width, height } = image.getSize();
    if (width < 2 || height < 2) {
        return true;
    }
    const bitmap = image.toBitmap();
    const stride = Math.max(4, Math.floor((width * height) / 500)) * 4;
    for (let index = 0; index < bitmap.length; index += stride) {
        if (bitmap[index] > 12 || bitmap[index + 1] > 12 || bitmap[index + 2] > 12) {
            return false;
        }
    }
    return true;
}

function openTargetPreview({ image, box, message, parent, stillAllowed }) {
    return new Promise((resolve) => {
        if (screenshotIsBlank(image)) {
            resolve(false);
            return;
        }
        const win = new BrowserWindow({
            width: 760,
            height: 640,
            parent: parent || undefined,
            modal: Boolean(parent),
            alwaysOnTop: true,
            show: true,
            webPreferences: {
                preload: path.join(__dirname, 'preview_preload.js'),
                nodeIntegration: false,
                contextIsolation: true,
                sandbox: true,
            },
        });
        let settled = false;
        let drawn = false;
        let renderTimer = null;
        let decisionTimer = null;
        const payload = {
            image: `data:image/jpeg;base64,${image}`,
            x: box.x,
            y: box.y,
            w: box.w,
            h: box.h,
            message,
        };
        const clearTimers = () => {
            clearTimeout(renderTimer);
            clearTimeout(decisionTimer);
        };
        const finish = (allowed) => {
            if (settled) {
                return;
            }
            settled = true;
            clearTimers();
            ipcMain.removeHandler('target-preview-payload');
            ipcMain.removeListener('target-preview-choice', onChoice);
            ipcMain.removeListener('target-preview-rendered', onRendered);
            ipcMain.removeListener('target-preview-failed', onFailed);
            const permitted = Boolean(allowed) && drawn && (typeof stillAllowed !== 'function' || stillAllowed());
            resolve(permitted);
            if (!win.isDestroyed()) {
                win.close();
            }
        };
        const fromThisWindow = (event) => event.sender === win.webContents;
        const onPayload = (event) => (fromThisWindow(event) ? payload : null);
        const onChoice = (event, allowed) => {
            if (!fromThisWindow(event)) {
                return;
            }
            if (allowed && !drawn) {
                return;
            }
            finish(Boolean(allowed));
        };
        const onRendered = (event) => {
            if (!fromThisWindow(event) || drawn) {
                return;
            }
            drawn = true;
            clearTimeout(renderTimer);
            decisionTimer = setTimeout(() => finish(false), DECISION_MS);
        };
        const onFailed = (event) => {
            if (fromThisWindow(event)) {
                finish(false);
            }
        };
        ipcMain.handle('target-preview-payload', onPayload);
        ipcMain.on('target-preview-choice', onChoice);
        ipcMain.on('target-preview-rendered', onRendered);
        ipcMain.on('target-preview-failed', onFailed);
        win.on('closed', () => finish(false));
        win.webContents.on('before-input-event', (_event, input) => {
            if (input.type === 'keyDown' && input.key === 'Escape') {
                finish(false);
            }
        });
        win.webContents.on('did-fail-load', () => finish(false));
        renderTimer = setTimeout(() => finish(false), RENDER_MS);
        win.loadFile(path.join(__dirname, 'target_preview.html'));
    });
}

module.exports = { openTargetPreview, screenshotIsBlank };
