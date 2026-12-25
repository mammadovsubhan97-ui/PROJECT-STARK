const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const { APP_NAME, cacheRoot, dataRoot, electronProfileDir } = require('./runtime_paths');

const root = path.join(__dirname, '..');
const manifest = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'));
const read = (name) => fs.readFileSync(path.join(root, name), 'utf8');

test('the beta has its own bundle identifier and visible name', () => {
    assert.equal(APP_NAME, 'JARVIS Beta');
    assert.equal(manifest.productName, APP_NAME);
    assert.equal(manifest.build.productName, APP_NAME);
    assert.equal(manifest.build.appId, 'com.projectstark.jarvis.beta');
    assert.equal(manifest.build.mac.extendInfo.CFBundleDisplayName, APP_NAME);
    assert.equal(manifest.build.mac.extendInfo.CFBundleName, APP_NAME);
});

test('default storage never uses the folders of another J.A.R.V.I.S. build', () => {
    const previous = process.env.JARVIS_DATA_DIR;
    delete process.env.JARVIS_DATA_DIR;
    try {
        const app = { isPackaged: true, getPath: () => '/Users/owner' };
        assert.equal(dataRoot(app), '/Users/owner/Library/Application Support/JARVIS Beta');
        assert.equal(electronProfileDir(app), '/Users/owner/Library/Application Support/JARVIS Beta/electron-profile');
        assert.equal(cacheRoot(app), '/Users/owner/Library/Caches/JARVIS Beta');
    } finally {
        if (previous !== undefined) {
            process.env.JARVIS_DATA_DIR = previous;
        }
    }
});

test('the keychain name and profile are set before the lock and the ready event', () => {
    const main = read('electron/main.js');
    const named = main.indexOf('app.setName(');
    const profile = main.indexOf("app.setPath('userData'");
    const lock = main.indexOf('app.requestSingleInstanceLock()');
    assert.ok(named > 0 && named < profile && profile < lock);
    assert.ok(lock < main.indexOf('app.whenReady()'));
});

test('every component uses the same beta port', () => {
    assert.match(read('electron/main.js'), /const BACKEND_PORT = 8642;/);
    assert.match(read('backend/server.py'), /port=8642,/);
    for (const name of ['src/App.jsx', 'src/workstation/LabDisplay.jsx', 'src/components/CodingLab.jsx', 'cspPolicy.js', 'index.html', 'lab.html']) {
        assert.match(read(name), /localhost:8642/, name);
        assert.doesNotMatch(read(name), /(localhost|127\.0\.0\.1):8000/, name);
    }
});
