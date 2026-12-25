const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const { isPackaged, resourcesRoot, dataRoot } = require('./runtime_paths');

test('development resources stay in the source repository', () => {
    const app = { isPackaged: false, getPath: () => '/Users/owner' };
    assert.equal(isPackaged(app), false);
    assert.equal(resourcesRoot(app, path.join('/repo', 'electron')), '/repo');
    assert.equal(dataRoot(app), path.join('/Users/owner', 'Library', 'Application Support', 'PROJECT-STARK'));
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
