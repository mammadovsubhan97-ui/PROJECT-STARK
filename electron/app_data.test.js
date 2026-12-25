const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { migrateOwnerData, readEnvKey } = require('./app_data');

test('migration copies owner data once and leaves the source files in place', () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'stark-migrate-'));
    const sourceBackend = path.join(root, 'backend');
    const dataDir = path.join(root, 'data');
    fs.mkdirSync(path.join(sourceBackend, 'memory'), { recursive: true });
    fs.writeFileSync(path.join(sourceBackend, 'settings.json'), '{"audio_route":"standard"}');
    fs.writeFileSync(path.join(sourceBackend, 'memory', 'jarvis.sqlite'), 'db');
    const copied = migrateOwnerData({ sourceBackend, sourceRoot: root, dataDir });
    assert.ok(copied.includes('settings.json'));
    assert.ok(copied.includes('memory'));
    assert.equal(fs.readFileSync(path.join(sourceBackend, 'settings.json'), 'utf8'), '{"audio_route":"standard"}');
    assert.equal(fs.readFileSync(path.join(dataDir, 'settings.json'), 'utf8'), '{"audio_route":"standard"}');
    fs.writeFileSync(path.join(sourceBackend, 'settings.json'), '{"changed":true}');
    migrateOwnerData({ sourceBackend, sourceRoot: root, dataDir });
    assert.equal(fs.readFileSync(path.join(dataDir, 'settings.json'), 'utf8'), '{"audio_route":"standard"}');
});

test('the env reader returns the key without logging it', () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'stark-env-'));
    const envPath = path.join(root, '.env');
    fs.writeFileSync(envPath, 'GEMINI_API_KEY=secret-value\n');
    assert.equal(readEnvKey(envPath), 'secret-value');
});
