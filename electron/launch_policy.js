const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

function canonicalLaunch(payload) {
    const ordered = {};
    for (const key of Object.keys(payload).sort()) {
        ordered[key] = payload[key];
    }
    return JSON.stringify(ordered);
}

function signLaunch(payload, token) {
    return crypto.createHmac('sha256', token).update(canonicalLaunch(payload)).digest('hex');
}

function verifyLaunch(payload, signature, token) {
    if (!token || typeof signature !== 'string' || !payload) {
        return false;
    }
    const expected = signLaunch(payload, token);
    if (signature.length !== expected.length) {
        return false;
    }
    return crypto.timingSafeEqual(Buffer.from(signature), Buffer.from(expected));
}

function acceptableName(name) {
    return typeof name === 'string'
        && name.length > 0
        && name.length <= 80
        && !name.startsWith('-')
        && !/[\0\\/]|[.][.]/.test(name);
}

function blockedHost(host) {
    const lowered = String(host || '').toLowerCase().replace(/\.$/, '');
    if (!lowered || lowered === 'localhost' || lowered === 'localhost.localdomain' || lowered.endsWith('.localhost') || lowered.endsWith('.local')) {
        return true;
    }
    const ipv4 = lowered.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
    if (ipv4) {
        const parts = ipv4.slice(1).map(Number);
        if (parts.some((part) => part > 255)) {
            return true;
        }
        const [a, b] = parts;
        if (a === 0 || a === 10 || a === 127) return true;
        if (a === 169 && b === 254) return true;
        if (a === 172 && b >= 16 && b <= 31) return true;
        if (a === 192 && b === 168) return true;
        if (a === 100 && b >= 64 && b <= 127) return true;
        if (a >= 224) return true;
        return false;
    }
    if (lowered.includes(':')) {
        return lowered === '::1' || lowered.startsWith('fe80') || lowered.startsWith('fc') || lowered.startsWith('fd');
    }
    return false;
}

function publicHostname(host) {
    const lowered = String(host || '').toLowerCase().replace(/\.$/, '');
    if (!lowered || lowered.length > 253) {
        return false;
    }
    const labels = lowered.split('.');
    if (labels.length < 2) {
        return false;
    }
    for (const label of labels) {
        if (!label || label.length > 63 || label.startsWith('-') || label.endsWith('-') || !/^[a-z0-9-]+$/.test(label)) {
            return false;
        }
    }
    return /^[a-z]{2,}$/.test(labels[labels.length - 1]);
}

function validateWebsite(raw) {
    if (typeof raw !== 'string' || raw.length === 0 || raw.length > 2000) {
        return null;
    }
    if (/[\n\r\t\0\\]/.test(raw) || raw.includes('@') || raw.toLowerCase().includes('%00')) {
        return null;
    }
    let text = raw.trim();
    if (!text.includes('://')) {
        text = `https://${text}`;
    }
    let parsed;
    try {
        parsed = new URL(text);
    } catch (err) {
        return null;
    }
    if (parsed.username || parsed.password || (parsed.protocol !== 'http:' && parsed.protocol !== 'https:')) {
        return null;
    }
    const host = (parsed.hostname || '').toLowerCase().replace(/\.$/, '');
    if (!host || blockedHost(host)) {
        return null;
    }
    const numeric = /^(\d{1,3}\.){3}\d{1,3}$/.test(host) || host.includes(':');
    if (!numeric && !publicHostname(host)) {
        return null;
    }
    const port = parsed.port ? `:${parsed.port}` : '';
    return `${parsed.protocol}//${host}${port}${parsed.pathname}${parsed.search}`;
}

function chooseApplication(displayName, installed) {
    if (!acceptableName(displayName)) {
        return { code: 'rejected' };
    }
    const wanted = displayName.toLowerCase();
    const unique = [];
    const seen = new Set();
    for (const item of installed || []) {
        if (!item || String(item.name || '').toLowerCase() !== wanted || seen.has(item.path)) {
            continue;
        }
        seen.add(item.path);
        unique.push(item);
    }
    if (unique.length === 0) {
        return { code: 'missing' };
    }
    if (unique.length > 1) {
        return { code: 'ambiguous', choices: unique.map((item) => item.path).join(', ') };
    }
    return { code: 'ready', app: unique[0] };
}

const DOCUMENT_EXTENSIONS = new Set([
    'pdf', 'txt', 'rtf', 'md', 'csv',
    'png', 'jpg', 'jpeg', 'gif', 'webp', 'heic', 'tif', 'tiff',
    'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx',
    'pages', 'numbers', 'key',
    'odt', 'ods', 'odp',
    'wav', 'mp3', 'm4a',
]);

function documentAllowed(name) {
    if (typeof name !== 'string' || name.startsWith('.')) {
        return false;
    }
    const dot = name.lastIndexOf('.');
    if (dot <= 0) {
        return false;
    }
    return DOCUMENT_EXTENSIONS.has(name.slice(dot + 1).toLowerCase());
}

function personalRootAllowed(root, home) {
    const bases = ['Desktop', 'Documents', 'Downloads'].map((name) => path.join(home, name));
    let real;
    try {
        if (fs.lstatSync(root).isSymbolicLink() || !fs.statSync(root).isDirectory()) {
            return false;
        }
        real = fs.realpathSync(root);
    } catch (err) {
        return false;
    }
    return bases.some((base) => {
        try {
            if (fs.lstatSync(base).isSymbolicLink()) {
                return false;
            }
            const baseReal = fs.realpathSync(base);
            if (real !== baseReal && !real.startsWith(baseReal + path.sep)) {
                return false;
            }
            let current = baseReal;
            const rest = path.relative(baseReal, real);
            if (rest === '') {
                return true;
            }
            for (const part of rest.split(path.sep)) {
                if (!part || part === '.' || part === '..') {
                    return false;
                }
                current = path.join(current, part);
                if (fs.lstatSync(current).isSymbolicLink()) {
                    return false;
                }
            }
            return true;
        } catch (err) {
            return false;
        }
    });
}

function exportModelsFolder(home) {
    const downloads = path.join(home, 'Downloads');
    const target = path.join(downloads, 'JARVIS Models');
    try {
        if (fs.lstatSync(downloads).isSymbolicLink() || !fs.statSync(downloads).isDirectory()) {
            return null;
        }
        if (!fs.existsSync(target)) {
            return target;
        }
        if (fs.lstatSync(target).isSymbolicLink() || !fs.statSync(target).isDirectory()) {
            return null;
        }
        return confinedFolder(target, home);
    } catch (err) {
        return null;
    }
}

function confinedExportFile(root, filePath, home) {
    const folder = exportModelsFolder(home);
    if (!folder || !root || typeof filePath !== 'string') {
        return null;
    }
    try {
        if (fs.realpathSync(root) !== fs.realpathSync(folder)) {
            return null;
        }
    } catch (err) {
        return null;
    }
    try {
        if (!fs.existsSync(folder) || fs.lstatSync(folder).isSymbolicLink()) {
            return null;
        }
        const target = path.resolve(filePath);
        const base = path.basename(target);
        if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.(stl|blend)$/i.test(base) || base.startsWith('.')) {
            return null;
        }
        const folderReal = fs.realpathSync(folder);
        const parentReal = fs.realpathSync(path.dirname(target));
        if (parentReal !== folderReal) {
            return null;
        }
        if (fs.lstatSync(target).isSymbolicLink() || !fs.statSync(target).isFile()) {
            return null;
        }
        return fs.realpathSync(target);
    } catch (err) {
        return null;
    }
}

function confinedFolder(root, home) {
    if (!personalRootAllowed(root, home)) {
        return null;
    }
    try {
        return fs.realpathSync(root);
    } catch (err) {
        return null;
    }
}

function confinedPythonFile(root, filePath) {
    if (typeof root !== 'string' || !root || typeof filePath !== 'string' || !filePath) {
        return null;
    }
    try {
        if (fs.lstatSync(root).isSymbolicLink()) {
            return null;
        }
        const rootReal = fs.realpathSync(root);
        const target = path.resolve(filePath);
        const parent = path.dirname(target);
        const base = path.basename(target);
        if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,60}\.py$/.test(base) || base.startsWith('.')) {
            return null;
        }
        if (fs.lstatSync(parent).isSymbolicLink()) {
            return null;
        }
        const parentReal = fs.realpathSync(parent);
        if (parentReal !== rootReal) {
            return null;
        }
        if (fs.lstatSync(target).isSymbolicLink()) {
            return null;
        }
        const current = path.join(parentReal, base);
        const stat = fs.statSync(current);
        if (!stat.isFile() || (stat.mode & 0o111)) {
            return null;
        }
        return current;
    } catch (err) {
        return null;
    }
}

function confinedDocument(root, filePath, home) {
    if (!personalRootAllowed(root, home) || typeof filePath !== 'string' || !filePath) {
        return null;
    }
    try {
        const rootReal = fs.realpathSync(root);
        const target = path.resolve(filePath);
        const parent = path.dirname(target);
        const base = path.basename(target);
        if (!base || base === '.' || base === '..' || fs.lstatSync(parent).isSymbolicLink()) {
            return null;
        }
        const parentReal = fs.realpathSync(parent);
        const relative = path.relative(rootReal, parentReal);
        if (relative.startsWith('..') || path.isAbsolute(relative)) {
            return null;
        }
        let current = rootReal;
        if (relative) {
            for (const part of relative.split(path.sep)) {
                if (!part || part === '.' || part === '..') {
                    return null;
                }
                current = path.join(current, part);
                if (fs.lstatSync(current).isSymbolicLink()) {
                    return null;
                }
            }
        }
        current = path.join(current, base);
        if (fs.lstatSync(current).isSymbolicLink()) {
            return null;
        }
        const stat = fs.statSync(current);
        if (!stat.isFile() || (stat.mode & 0o111) || !documentAllowed(base)) {
            return null;
        }
        return current;
    } catch (err) {
        return null;
    }
}

function validateMediaUrl(kind, raw) {
    let url;
    try {
        url = new URL(raw);
    } catch (err) {
        return null;
    }
    if (url.protocol !== 'https:' || url.username || url.password || url.port || url.hash) {
        return null;
    }
    const host = url.hostname.toLowerCase();
    const names = [...url.searchParams.keys()];
    if (kind === 'google-search') {
        const query = url.searchParams.get('q') || '';
        if (host !== 'www.google.com' || url.pathname !== '/search' || names.length !== 1 || names[0] !== 'q' || !query) {
            return null;
        }
        return `https://www.google.com/search?${url.searchParams.toString()}`;
    }
    if (kind === 'youtube-search') {
        const query = url.searchParams.get('search_query') || '';
        if (host !== 'www.youtube.com' || url.pathname !== '/results' || names.length !== 1 || names[0] !== 'search_query' || !query) {
            return null;
        }
        return `https://www.youtube.com/results?${url.searchParams.toString()}`;
    }
    if (kind === 'youtube-video') {
        const videoId = url.searchParams.get('v') || '';
        if (host !== 'www.youtube.com' || url.pathname !== '/watch' || names.length !== 1 || !/^[A-Za-z0-9_-]{11}$/.test(videoId)) {
            return null;
        }
        return `https://www.youtube.com/watch?v=${videoId}`;
    }
    return null;
}

function launchChoice(appPath, runningPaths, inflightPaths) {
    if ((inflightPaths || new Set()).has(appPath)) {
        return 'duplicate';
    }
    if ((runningPaths || new Set()).has(appPath)) {
        return 'already-open';
    }
    return 'open';
}

module.exports = {
    canonicalLaunch,
    signLaunch,
    verifyLaunch,
    acceptableName,
    validateWebsite,
    validateMediaUrl,
    chooseApplication,
    launchChoice,
    documentAllowed,
    personalRootAllowed,
    confinedDocument,
    confinedFolder,
    confinedPythonFile,
    exportModelsFolder,
    confinedExportFile,
};
