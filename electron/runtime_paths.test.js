const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const { isPackaged, resourcesRoot, dataRoot, electronProfileDir, cacheRoot } = require('./runtime_paths');

test('development resources stay in the source repository', () => {
    const app = { isPackaged: false, getPath: () => '/Users/owner' };
    assert.equal(isPackaged(app), false);
    assert.equal(resourcesRoot(app, path.join('/repo', 'electron')), '/repo');
    assert.equal(dataRoot(app), path.join('/Users/owner', 'Library', 'Application Support', 'JARVIS Beta'));
});

test('an isolated data directory overrides the default Application Support path', () => {
    const previous = process.env.JARVIS_DATA_DIR;
    process.env.JARVIS_DATA_DIR = '/tmp/jarvis-isolated-data';
    try {
        const app = { isPackaged: true, getPath: () => '/Users/owner' };
        assert.equal(dataRoot(app), path.resolve('/tmp/jarvis-isolated-data'));
    } finally {
        if (previous === undefined) {
            delete process.env.JARVIS_DATA_DIR;
        } else {
            process.env.JARVIS_DATA_DIR = previous;
        }
    }
});

test('an isolated data directory also moves the Electron profile and caches', () => {
    const previous = process.env.JARVIS_DATA_DIR;
    try {
        const app = { isPackaged: true, getPath: () => '/Users/owner' };
        process.env.JARVIS_DATA_DIR = '/tmp/jarvis-isolated-data';
        assert.equal(electronProfileDir(app), path.resolve('/tmp/jarvis-isolated-data/electron-profile'));
        assert.equal(cacheRoot(app), path.resolve('/tmp/jarvis-isolated-data/caches'));
    } finally {
        if (previous === undefined) {
            delete process.env.JARVIS_DATA_DIR;
        } else {
            process.env.JARVIS_DATA_DIR = previous;
        }
    }
});

test('a packaged app reads helpers from Resources', () => {
    const previous = process.resourcesPath;
    process.resourcesPath = '/Applications/J.A.R.V.I.S.app/Contents/Resources';
    try {
        const app = { isPackaged: true };
        assert.equal(isPackaged(app), true);
        assert.equal(resourcesRoot(app, '/ignored'), '/Applications/J.A.R.V.I.S.app/Contents/Resources');
    } finally {
        process.resourcesPath = previous;
    }
});
