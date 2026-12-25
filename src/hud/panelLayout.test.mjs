import test from 'node:test';
import assert from 'node:assert/strict';
import { nextPanelMode, panelFrame } from './panelLayout.js';

test('minimized panels collapse to a title bar and expanded panels fill the window', () => {
    const minimized = panelFrame({
        mode: 'minimized',
        position: { x: 400, y: 300 },
        size: { w: 800, h: 500 },
        width: 1280,
        height: 800,
    });
    assert.equal(minimized.h, 36);
    const expanded = panelFrame({
        mode: 'expanded',
        position: { x: 400, y: 300 },
        size: { w: 800, h: 500 },
        width: 1280,
        height: 800,
    });
    assert.equal(expanded.w, 1264);
    assert.equal(nextPanelMode('normal', 'minimize'), 'minimized');
    assert.equal(nextPanelMode('minimized', 'minimize'), 'normal');
});
