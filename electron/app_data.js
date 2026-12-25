const fs = require('fs');
const path = require('path');

const MIGRATE_FILES = [
    'settings.json',
    'folder_aliases.json',
    'printer_credentials.json',
];

function ensureDir(directory) {
    fs.mkdirSync(directory, { recursive: true, mode: 0o700 });
}

function copyIfMissing(source, destination) {
    if (!fs.existsSync(source) || fs.existsSync(destination)) {
        return false;
    }
    ensureDir(path.dirname(destination));
    fs.copyFileSync(source, destination);
    return true;
}

function copyTreeIfMissing(source, destination) {
    if (!fs.existsSync(source) || fs.existsSync(destination)) {
        return false;
    }
    fs.cpSync(source, destination, { recursive: true });
    return true;
}

function migrateOwnerData({ sourceBackend, sourceRoot, dataDir }) {
    ensureDir(dataDir);
    const copied = [];
    for (const name of MIGRATE_FILES) {
        if (copyIfMissing(path.join(sourceBackend, name), path.join(dataDir, name))) {
            copied.push(name);
        }
    }
    if (copyTreeIfMissing(path.join(sourceBackend, 'memory'), path.join(dataDir, 'memory'))) {
        copied.push('memory');
    }
    if (copyTreeIfMissing(path.join(sourceBackend, 'long_term_memory'), path.join(dataDir, 'long_term_memory'))) {
        copied.push('long_term_memory');
    }
    if (sourceRoot && copyTreeIfMissing(path.join(sourceRoot, 'projects'), path.join(dataDir, 'projects'))) {
        copied.push('projects');
    }
    const marker = path.join(dataDir, 'migration.json');
    if (!fs.existsSync(marker)) {
        fs.writeFileSync(marker, JSON.stringify({
            migratedAt: new Date().toISOString(),
            copied,
            sourcePreserved: true,
        }, null, 2));
    }
    return copied;
}

function writeSecretFile(filePath, value) {
    ensureDir(path.dirname(filePath));
    fs.writeFileSync(filePath, String(value || ''), { encoding: 'utf8', mode: 0o600 });
    fs.chmodSync(filePath, 0o600);
}

function readEnvKey(envPath) {
    if (!fs.existsSync(envPath)) {
        return '';
    }
    const text = fs.readFileSync(envPath, 'utf8');
    for (const line of text.split(/\r?\n/)) {
        const match = line.match(/^\s*GEMINI_API_KEY\s*=\s*(.*)\s*$/);
        if (match) {
            return match[1].replace(/^['"]|['"]$/g, '').trim();
        }
    }
    return '';
}

module.exports = {
    migrateOwnerData,
    writeSecretFile,
    readEnvKey,
    copyIfMissing,
};
