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

function dataRoot(app) {
    return path.join(app.getPath('home'), 'Library', 'Application Support', 'PROJECT-STARK');
}

module.exports = {
    isPackaged,
    resourcesRoot,
    backendRoot,
    frontendIndex,
    frontendPage,
    bundledPython,
    nativeRoot,
    dataRoot,
};
