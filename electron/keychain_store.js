const fs = require('fs');
const path = require('path');

const ACCOUNT = 'gemini-api-key';

function storePath(dataDir) {
    return path.join(dataDir, 'keychain', `${ACCOUNT}.bin`);
}

function saveGeminiKey(safeStorage, dataDir, key) {
    if (!key) {
        return false;
    }
    if (!safeStorage || !safeStorage.isEncryptionAvailable()) {
        return false;
    }
    const encrypted = safeStorage.encryptString(String(key));
    fs.mkdirSync(path.dirname(storePath(dataDir)), { recursive: true, mode: 0o700 });
    fs.writeFileSync(storePath(dataDir), encrypted, { mode: 0o600 });
    return true;
}

function loadGeminiKey(safeStorage, dataDir) {
    const filePath = storePath(dataDir);
    if (!fs.existsSync(filePath) || !safeStorage || !safeStorage.isEncryptionAvailable()) {
        return '';
    }
    try {
        return safeStorage.decryptString(fs.readFileSync(filePath));
    } catch (err) {
        return '';
    }
}

module.exports = {
    saveGeminiKey,
    loadGeminiKey,
    storePath,
};
