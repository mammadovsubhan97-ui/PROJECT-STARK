const test = require('node:test');
const assert = require('node:assert/strict');
const {
    actionCurrent,
    actionError,
    blockedApplication,
    elementMatches,
    helperLaunchArgs,
    inputPayload,
    needsConfirm,
    signInput,
    verifyInput,
} = require('./input_policy');

test('terminals, shortcuts, and password-shaped actions stay blocked', () => {
    assert.equal(blockedApplication('Terminal'), true);
    assert.equal(actionError(inputPayload({ kind: 'shortcut', name: 'Thonny', shortcut: 'f5', request: 1, epoch: 1 })), 'rejected');
    assert.equal(actionError(inputPayload({ kind: 'shortcut', name: 'Thonny', shortcut: 'cmd+v', request: 1, epoch: 1 })), 'rejected');
    assert.equal(actionError(inputPayload({ kind: 'type', name: 'Thonny', element: '0', text: 'print(1)', source: 'generated', preview: 'true', request: 1, epoch: 1 })), '');
    assert.equal(actionError(inputPayload({ kind: 'type', name: 'Thonny', element: '0', text: 'print(1)', source: 'generated', request: 1, epoch: 1 })), 'rejected');
    assert.equal(actionError(inputPayload({ kind: 'type', name: 'Thonny', element: '0', text: 'print("hello")\n', source: 'dictated', request: 1, epoch: 1 })), 'rejected');
    assert.equal(actionError(inputPayload({ kind: 'type', name: 'Chrome', element: '0', text: 'jarvis', source: 'dictated', request: 1, epoch: 1 })), '');
    assert.equal(actionCurrent({ granted: true, cancelled: false, generation: 2 }, 2), true);
    assert.equal(actionCurrent({ granted: true, cancelled: false, generation: 3 }, 2), false);
    assert.equal(actionCurrent({ granted: false, cancelled: false, generation: 2 }, 2), false);
    assert.equal(needsConfirm(inputPayload({ kind: 'click', name: 'Thonny', element: '1', label: 'Run', request: 1, epoch: 1 })), true);
    assert.equal(needsConfirm(inputPayload({ kind: 'shortcut', name: 'Thonny', shortcut: 'cmd+s', request: 1, epoch: 1 })), true);
    assert.equal(elementMatches('editor', { title: '', kind: 'editor' }), true);
    assert.equal(elementMatches('YouTube search bar', { title: 'Search', kind: 'search' }), true);
    assert.equal(elementMatches('YouTube search bar', { title: 'Address and search bar', kind: 'field' }), false);
    assert.equal(elementMatches('Run', { title: 'Stop', kind: 'button' }), false);
    const launch = helperLaunchArgs('/Apps/JarvisInput.app', {
        request: '/tmp/request.json',
        output: '/tmp/out.json',
        error: '/tmp/err.txt',
    }, false);
    assert.deepEqual(launch.slice(0, 4), ['-n', '-W', '-g', '-a']);
    assert.equal(launch[4], '/Apps/JarvisInput.app');
    assert.equal(launch.at(-1), 'JARVIS_AX_PROMPT=0');
});

test('a signed typing payload verifies and does not trust a changed program', () => {
    const payload = inputPayload({
        kind: 'type',
        name: 'Thonny',
        element: '0/1',
        text: 'print(1)\n',
        preview: 'true',
        request: 4,
        epoch: 1,
        amount: 0,
        source: 'generated',
    });
    const token = 'ab'.repeat(32);
    const signature = signInput(payload, token);
    assert.equal(signature, 'af150158089c3e54e3a6f9a9767790b2451b314e6c4f651d86678025ae92380a');
    assert.equal(verifyInput(payload, signature, token), true);
    const changed = { ...payload, text: 'print(2)\n' };
    assert.equal(verifyInput(changed, signature, token), false);
    const dropped = { ...payload };
    delete dropped.source;
    assert.equal(verifyInput(inputPayload(dropped), signature, token), false);
    assert.equal(verifyInput(inputPayload({ ...dropped, source: 'generated' }), signature, token), true);
    assert.equal(signature.length, 64);
});
