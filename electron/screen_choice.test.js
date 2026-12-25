const test = require('node:test');
const assert = require('node:assert/strict');
const { chooseSource, fitLongEdge, matchWindowSource, settleFailure } = require('./screen_choice');

const sources = [
    { id: 'screen:1', name: 'Built-in Retina', kind: 'screen', internal: true, label: 'Color LCD' },
    { id: 'screen:2', name: 'External Display', kind: 'screen', internal: false, label: 'External Monitor' },
    { id: 'window:9', name: 'Terminal', kind: 'window', internal: false, label: '' },
    { id: 'window:4', name: 'homework.py — Code', kind: 'window', internal: false, label: '' },
];

test('built-in and external displays stay distinct', () => {
    assert.equal(chooseSource(sources, 'my macbook', 'external').id, 'screen:1');
    assert.equal(chooseSource(sources, 'the external monitor', 'built-in').id, 'screen:2');
    assert.equal(chooseSource(sources, '', 'external').id, 'screen:2');
    assert.equal(chooseSource(sources, '', 'built-in').id, 'screen:1');
});

test('an application window is chosen by name', () => {
    assert.equal(chooseSource(sources, 'Terminal', 'built-in').id, 'window:9');
    assert.equal(chooseSource(sources, 'the code window', 'built-in').id, 'window:4');
});

test('a window number matches the desktopCapturer id', () => {
    const live = [
        { id: 'window:104:0', name: 'Iron Man Technology Explanation' },
        { id: 'window:257:0', name: 'PROJECT-STARK — -zsh' },
        { id: 'screen:1:0', name: 'Entire screen' },
    ];
    const matched = matchWindowSource(live, { window: '104', title: 'YouTube' }, 'Google Chrome');
    assert.equal(matched.id, 'window:104:0');
    assert.equal(matchWindowSource(live, { window: '104' }, 'Google Chrome').name, 'Iron Man Technology Explanation');
    assert.equal(matchWindowSource(live, { window: '', title: '' }, 'Google Chrome'), null);
    assert.equal(matchWindowSource(live, { window: '9', title: 'Thonny' }, 'Thonny'), null);
    const chrome = [{ id: 'window:104:0', name: 'Iron Man Technology Explanation' }];
    const longTitle = 'Iron Man Technology Explanation - Google Chrome - Owner';
    const owned = [
        { owner: 'Google Chrome', id: 111, layer: 0, x: 0, y: 37, w: 1470, h: 166 },
        { owner: 'Google Chrome', id: 104, layer: 0, x: 0, y: 159, w: 1470, h: 797 },
    ];
    const frame = { window: '111', title: '', x: 0, y: 159, w: 1470, h: 797 };
    assert.equal(matchWindowSource(chrome, frame, 'Google Chrome', owned).id, 'window:104:0');
    assert.equal(matchWindowSource(chrome, { window: '', title: longTitle }, 'Google Chrome'), null);
    assert.equal(matchWindowSource(live.concat(chrome), { window: '', title: longTitle }, 'Google Chrome'), null);
    const youtube = [
        { id: 'window:50:0', name: 'YouTube' },
        { id: 'window:104:0', name: 'Home - YouTube' },
    ];
    assert.equal(matchWindowSource(youtube, { window: '999', title: 'YouTube', x: 40, y: 40, w: 800, h: 600 }, 'Google Chrome', owned), null);
    const twins = owned.concat([{ owner: 'Google Chrome', id: 200, layer: 0, x: 0, y: 159, w: 1470, h: 797 }]);
    assert.equal(matchWindowSource(chrome, { window: 'missing', x: 0, y: 159, w: 1470, h: 797 }, 'Google Chrome', twins), null);
    const thonnySources = [{ id: 'window:689:0', name: 'Thonny' }];
    const thonnyOwned = [
        { owner: 'Thonny', id: 705, layer: 0, alpha: 0, x: 0, y: 37, w: 1470, h: 44 },
        { owner: 'Thonny', id: 689, layer: 0, alpha: 1, x: 0, y: 37, w: 1470, h: 919 },
    ];
    const editor = { window: '705', title: 'Thonny', x: 0, y: 37, w: 1470, h: 919 };
    assert.equal(matchWindowSource(thonnySources, editor, 'Thonny', thonnyOwned).id, 'window:689:0');
    assert.equal(matchWindowSource(thonnySources, { ...editor, window: '689' }, 'Thonny', thonnyOwned).id, 'window:689:0');
    assert.equal(matchWindowSource(
        [{ id: 'window:110:0', name: 'Home - YouTube' }],
        { window: '110', x: 0, y: 159, w: 1470, h: 797 },
        'Google Chrome',
        [{ owner: 'Google Chrome', id: 110, layer: 0, alpha: 1, x: 0, y: 159, w: 1470, h: 797 }],
    ).id, 'window:110:0');
    const calculatorSources = [{ id: 'window:44:0', name: 'Calculator' }];
    const calculatorOwned = [
        { owner: 'Calculator', id: 44, layer: 0, alpha: 1, x: 80, y: 80, w: 230, h: 320 },
    ];
    assert.equal(matchWindowSource(
        calculatorSources,
        { window: '0', title: 'Calculator', x: 80, y: 80, w: 230, h: 320 },
        'Calculator',
        calculatorOwned,
    ).id, 'window:44:0');
    assert.equal(matchWindowSource(
        [{ id: 'window:91:0', name: 'Calculator' }],
        { window: '44', title: 'Calculator', x: 80, y: 80, w: 230, h: 320 },
        'calculator',
        calculatorOwned,
    ).id, 'window:91:0');
    assert.equal(matchWindowSource(
        [{ id: 'window:91:0', name: 'Calculator' }, { id: 'window:92:0', name: 'Calculator Help' }],
        { window: '44', title: 'Calculator', x: 80, y: 80, w: 230, h: 320 },
        'Calculator',
        calculatorOwned,
    ), null);
    assert.equal(matchWindowSource(
        [{ id: 'window:12:0', name: 'Untitled' }, { id: 'window:13:0', name: 'Notes' }],
        { window: '12', title: 'Untitled', x: 10, y: 10, w: 400, h: 300 },
        'TextEdit',
        [{ owner: 'TextEdit', id: 12, layer: 0, alpha: 1, x: 10, y: 10, w: 400, h: 300 }],
    ).id, 'window:12:0');
});

test('a persistent dialog stays a dialog instead of a stale window', () => {
    assert.deepEqual(settleFailure({ code: 'dialog' }), { code: 'dialog', detail: '' });
    assert.deepEqual(settleFailure({ code: 'not-front' }), { code: 'not-front', detail: 'focus-unconfirmed' });
});

test('the long edge is capped without enlarging a small image', () => {
    assert.deepEqual(fitLongEdge(3024, 1964, 2048).width, 2048);
    assert.deepEqual(fitLongEdge(800, 600, 2048), { width: 800, height: 600 });
});
