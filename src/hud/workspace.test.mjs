import test from 'node:test';
import assert from 'node:assert/strict';
import { clampPanel, recoverLayout, snapPanel } from './workspace.js';

test('off-screen panels recover into the viewport', () => {
    const recovered = recoverLayout(
        { coding: { x: -400, y: 4000 } },
        { coding: { w: 800, h: 600 } },
        1280,
        800,
    );
    assert.ok(recovered.coding.x > 0);
    assert.ok(recovered.coding.y < 800);
});

test('panels snap to nearby edges and stay clamped', () => {
    const snapped = snapPanel({ x: 40, y: 80 }, { w: 200, h: 120 }, 1280, 800);
    assert.ok(snapped.x >= 100);
    const clamped = clampPanel({ x: 5000, y: -20 }, { w: 200, h: 120 }, 1280, 800);
    assert.ok(clamped.x < 1280);
    assert.ok(clamped.y > 0);
});
