import test from 'node:test';
import assert from 'node:assert/strict';
import { contentSize, dashboardBands, fitsViewport } from './viewportLayout.js';

test('owner display sizes keep the toolbar and command input inside the viewport', () => {
    for (const size of [
        { width: 1470, height: 956 },
        { width: 1280, height: 800 },
        { width: 1100, height: 720 },
        { width: 960, height: 640 },
    ]) {
        const content = contentSize(size);
        const bands = dashboardBands(content.height);
        assert.equal(content.width, size.width);
        assert.equal(content.height, size.height);
        assert.equal(fitsViewport(content.height), true);
        assert.ok(bands.core >= 120);
        assert.ok(bands.chat >= 132);
        assert.ok(bands.tools >= 76);
        assert.ok(bands.total <= content.height);
    }
});

test('content size stays in CSS pixels for Retina windows', () => {
    const content = contentSize({ width: 1470, height: 956 });
    assert.equal(content.width, 1470);
    assert.equal(content.height, 956);
});
