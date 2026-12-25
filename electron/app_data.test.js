const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { writeSecretFile } = require('./app_data');

test('secret files are readable only by the owner', () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'stark-secret-'));
    const target = path.join(root, 'nested', 'key');
    writeSecretFile(target, 'value');
    assert.equal(fs.readFileSync(target, 'utf8'), 'value');
    assert.equal(fs.statSync(target).mode & 0o777, 0o600);
    fs.rmSync(root, { recursive: true, force: true });
});

test('the beta has no code path that imports data from another copy', () => {
    const source = ['main.js', 'app_data.js', 'runtime_paths.js', 'keychain_store.js']
        .map((name) => fs.readFileSync(path.join(__dirname, name), 'utf8')).join('\n');
    assert.doesNotMatch(source, /migrateOwnerData|readEnvKey|PROJECT-STARK/);
});
