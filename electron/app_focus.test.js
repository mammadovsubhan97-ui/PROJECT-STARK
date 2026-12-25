const test = require('node:test');
const assert = require('node:assert/strict');
const {
    bundleIdFromInfo,
    focusConfirmed,
    followupApplication,
    launchFocusCode,
    needsReactivate,
    sameBundle,
} = require('./app_focus');

test('an already open application is brought forward only after its bundle is frontmost', () => {
    assert.equal(bundleIdFromInfo('"CFBundleIdentifier"="com.apple.calculator"'), 'com.apple.calculator');
    assert.equal(sameBundle('com.apple.calculator', 'com.apple.calculator'), true);
    assert.equal(sameBundle('com.github.Electron', 'com.apple.calculator'), false);
    assert.equal(launchFocusCode(true, true), 'already-open');
    assert.equal(launchFocusCode(false, true), 'opened');
    assert.equal(launchFocusCode(true, false), 'unverified');
    assert.equal(needsReactivate('not-front'), true);
    assert.equal(focusConfirmed('listed'), true);
    assert.equal(focusConfirmed('not-front'), false);
    assert.equal(focusConfirmed('dialog'), false);
});

test('a follow-up keeps the current application only when the request does not name another', () => {
    assert.equal(followupApplication('', 'Calculator'), 'Calculator');
    assert.equal(followupApplication('Calculator', 'TextEdit'), 'Calculator');
    assert.equal(followupApplication('', ''), '');
});
