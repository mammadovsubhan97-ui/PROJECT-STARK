const fs = require('fs');
const path = require('path');

const CONNECT_APP = '/Applications/Bambu Connect.app';
const CONNECT_VERSION = '1.0.0';

function jobsRoot(projectRoot) {
    try {
        return fs.realpathSync(path.resolve(projectRoot, 'projects', 'print', 'jobs'));
    } catch (err) {
        return null;
    }
}

function confinedJobArchive(projectRoot, rawPath) {
    if (typeof rawPath !== 'string' || !rawPath || rawPath.includes('\0')) {
        return null;
    }
    let resolved;
    try {
        resolved = fs.realpathSync(rawPath);
    } catch (err) {
        return null;
    }
    const root = jobsRoot(projectRoot);
    if (!root) {
        return null;
    }
    const relative = path.relative(root, resolved);
    if (!relative || relative.startsWith('..') || path.isAbsolute(relative)) {
        return null;
    }
    if (!resolved.endsWith('.gcode.3mf')) {
        return null;
    }
    try {
        const stat = fs.lstatSync(rawPath);
        if (stat.isSymbolicLink() || !stat.isFile()) {
            return null;
        }
    } catch (err) {
        return null;
    }
    return resolved;
}

function connectDisplayName(name, filePath) {
    const raw = String(name || '').trim() || path.basename(String(filePath || ''));
    if (!raw || /[\0\n\r]/.test(raw)) {
        return null;
    }
    const label = path.basename(raw);
    const lower = label.toLowerCase();
    if (lower.endsWith('.gcode.3mf') || lower.endsWith('.3mf')) {
        return label;
    }
    const stem = (lower.endsWith('.stl') ? label.slice(0, -4) : label).replace(/^[ .]+|[ .]+$/g, '');
    return `${stem || 'JARVIS'}.gcode.3mf`;
}

function importFileUrl(filePath, name) {
    const label = connectDisplayName(name, filePath);
    if (!filePath || !label) {
        return null;
    }
    return (
        'bambu-connect://import-file'
        + `?path=${encodeURIComponent(filePath)}`
        + `&name=${encodeURIComponent(label)}`
        + `&version=${CONNECT_VERSION}`
    );
}

function approvedImportUrl(projectRoot, payload) {
    const data = payload && typeof payload === 'object' ? payload : {};
    const archive = confinedJobArchive(projectRoot, data.path);
    if (!archive) {
        return null;
    }
    return importFileUrl(archive, data.name || path.basename(archive, '.gcode.3mf'));
}

function connectInstalled() {
    try {
        return fs.statSync(CONNECT_APP).isDirectory();
    } catch (err) {
        return false;
    }
}

module.exports = {
    CONNECT_APP,
    CONNECT_VERSION,
    confinedJobArchive,
    connectDisplayName,
    importFileUrl,
    approvedImportUrl,
    connectInstalled,
};
