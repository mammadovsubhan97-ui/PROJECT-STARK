const test = require('node:test');
const assert = require('node:assert/strict');
const {
    allowVisual,
    aspectOk,
    boundsFresh,
    mapTarget,
    pointInside,
    signVisual,
    fileOpenPanel,
    openPanelClickAllowed,
    unexpectedDialog,
    verifyVisual,
    visualPayload,
} = require('./visual_target');

const external = { x: 1920, y: 25, w: 1920, h: 1080, window: '9', title: 'Thonny' };
const box = { x: 100, y: 80, w: 400, h: 300 };

test('a normalized box maps to screen points on a Retina display and an external display', () => {
    const point = mapTarget(box, external);
    assert.equal(point.x, 2496);
    assert.equal(point.y, 273.4);
    const retina = mapTarget(box, { x: 0, y: 0, w: 1512, h: 982 });
    const sameAspectImage = { w: 3024, h: 1964 };
    assert.equal(aspectOk(sameAspectImage, { w: 1512, h: 982 }), true);
    assert.equal(aspectOk({ w: 1000, h: 1000 }, { w: 1512, h: 982 }), false);
    assert.equal(pointInside(retina, { x: 0, y: 0, w: 1512, h: 982 }), true);
    assert.equal(pointInside({ x: 1919, y: 10 }, external), false);
});

test('a moved window, a changed title, or a dialog is not reusable', () => {
    assert.equal(boundsFresh(external, { ...external, y: 30 }), true);
    assert.equal(boundsFresh(external, { ...external, y: 40 }), false);
    assert.equal(boundsFresh(external, { ...external, window: '10' }), false);
    assert.equal(boundsFresh(external, { ...external, title: 'Open' }), false);
    const caret = { ...external, title: 'Thonny  -  <untitled>  @  1 : 3' };
    assert.equal(boundsFresh(caret, { ...caret, title: 'Thonny  -  <untitled>  @  1 : 15' }), true);
    assert.equal(boundsFresh(caret, { ...caret, title: 'Thonny  -  hello.py  @  1 : 1' }), false);
    assert.equal(unexpectedDialog('Open', 'AXSheet', 'editor'), true);
    assert.equal(unexpectedDialog('Open', 'AXSheet', 'Open'), false);
    assert.equal(unexpectedDialog('Thonny', 'AXWindow', 'editor'), false);
    assert.equal(unexpectedDialog('Save', 'AXDialog', 'document'), true);
    assert.equal(unexpectedDialog('Untitled', 'AXWindow', 'editor'), false);
    assert.equal(fileOpenPanel('Open', 'AXWindow'), true);
    assert.equal(openPanelClickAllowed('New Document'), true);
    assert.equal(openPanelClickAllowed('Open'), false);
    assert.equal(unexpectedDialog('Save', 'AXDialog', 'New Document'), true);
});

test('Thonny typing needs a positive editor cue and still refuses the shell', () => {
    assert.equal(allowVisual('Thonny', 'type', 'editor', 'line_numbers', box, 'editor'), true);
    assert.equal(allowVisual('Thonny', 'type', 'editor', '', box, 'editor'), false);
    assert.equal(allowVisual('Thonny', 'type', 'editor', 'prompt', box, 'editor'), false);
    assert.equal(allowVisual('Thonny', 'type', 'editor', 'line_numbers file_tab', { x: 100, y: 700, w: 400, h: 200 }, 'editor'), false);
    assert.equal(allowVisual('Thonny', 'type', 'shell', 'line_numbers', box, 'editor'), false);
    assert.equal(allowVisual('Thonny', 'type', 'unknown', 'line_numbers', box, 'editor'), false);
    assert.equal(allowVisual('Google Chrome', 'click', 'control', 'address', box, 'YouTube search bar'), false);
    assert.equal(allowVisual('Safari', 'click', 'search', 'search', box, 'YouTube search bar'), true);
});

test('the visual signature covers the box and the text', () => {
    const payload = visualPayload({
        kind: 'aim',
        name: 'Thonny',
        request: 3,
        epoch: 1,
        capture: 'abc',
        label: 'editor',
        text: 'print(1)\n',
        x: 100,
        y: 80,
        w: 400,
        h: 300,
        preview: 'true',
        region: 'editor',
        cues: 'line_numbers',
        source: 'generated',
    });
    const token = 'ab'.repeat(32);
    assert.equal(signVisual(payload, token), 'e77e177e31973a4e53a282b63af463f9dc0cb516ed0b0b3a9172025c270b7ff3');
    assert.equal(signVisual(payload, token).length, 64);
    assert.notEqual(signVisual({ ...payload, text: 'print(2)\n' }, token), signVisual(payload, token));
    const signature = signVisual(payload, token);
    const dropped = { ...payload };
    delete dropped.source;
    assert.equal(verifyVisual(visualPayload(dropped), signature, token), false);
    assert.equal(verifyVisual(visualPayload({ ...dropped, source: 'generated' }), signature, token), true);
});
