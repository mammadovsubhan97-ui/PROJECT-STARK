const fs = require('fs');
const path = require('path');

function ensureDir(directory) {
    fs.mkdirSync(directory, { recursive: true, mode: 0o700 });
}

function writeSecretFile(filePath, value) {
    ensureDir(path.dirname(filePath));
    fs.writeFileSync(filePath, String(value || ''), { encoding: 'utf8', mode: 0o600 });
    fs.chmodSync(filePath, 0o600);
}

module.exports = {
    writeSecretFile,
};
