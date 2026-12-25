const fs = require('fs');
const path = require('path');

function isPackaged(app) {
    return Boolean(app && app.isPackaged) || process.env.JARVIS_PACKAGED === '1';
}

function resourcesRoot(app, dirname) {
    if (isPackaged(app) && process.resourcesPath) {
        return process.resourcesPath;
    }
    return path.resolve(dirname, '..');
}

function backendRoot(app, dirname) {
    return path.join(resourcesRoot(app, dirname), 'backend');
}

function frontendIndex(app, dirname) {
    const packaged = path.join(resourcesRoot(app, dirname), 'dist', 'index.html');
    if (fs.existsSync(packaged)) {
        return packaged;
    }
    return path.join(path.resolve(dirname, '..'), 'dist', 'index.html');
}

function frontendPage(app, dirname, page) {
    const name = page === 'lab.html' ? 'lab.html' : 'index.html';
    return path.join(path.dirname(frontendIndex(app, dirname)), name);
}

function bundledPython(app, dirname) {
    const candidate = path.join(resourcesRoot(app, dirname), 'runtime', 'python', 'bin', 'python');
    return fs.existsSync(candidate) ? candidate : null;
}

function nativeRoot(app, dirname) {
    return path.join(resourcesRoot(app, dirname), 'native');
}

// The public beta never shares a folder, profile, or cache with another J.A.R.V.I.S. build.
const APP_NAME = 'JARVIS Beta';

function dataRoot(app) {
    const override = String(process.env.JARVIS_DATA_DIR || '').trim();
    if (override) {
        return path.resolve(override);
    }
    return path.join(app.getPath('home'), 'Library', 'Application Support', APP_NAME);
}

// The Chromium profile holds cookies, local storage, and the single-instance lock.
function electronProfileDir(app) {
    return path.join(dataRoot(app), 'electron-profile');
}

function cacheRoot(app) {
    if (String(process.env.JARVIS_DATA_DIR || '').trim()) {
        return path.join(dataRoot(app), 'caches');
    }
    return path.join(app.getPath('home'), 'Library', 'Caches', APP_NAME);
}

module.exports = {
    APP_NAME,
    electronProfileDir,
    cacheRoot,
    isPackaged,
    resourcesRoot,
    backendRoot,
    frontendIndex,
    frontendPage,
    bundledPython,
    nativeRoot,
    dataRoot,
};
