import test from 'node:test';
import assert from 'node:assert/strict';
import { classifyHands, createGestureSession } from './engine.js';
import { gestureMayActivate, isSensitiveLabel } from './safety.js';

function hand(indexX, pinch = false) {
    const landmarks = Array.from({ length: 21 }, () => ({ x: 0.5, y: 0.5 }));
    landmarks[8] = { x: indexX, y: 0.45 };
    landmarks[4] = { x: pinch ? indexX + 0.005 : indexX + 0.12, y: 0.452 };
    return landmarks;
}

test('pinch starts once and lost hands cancel the gesture', () => {
    const session = createGestureSession();
    const first = classifyHands([hand(0.5, true)], session, 1000);
    assert.ok(first.some((event) => event.type === 'pinch-start'));
    const lost = [];
    for (let i = 0; i < 10; i += 1) lost.push(...classifyHands([], session, 1100 + i));
    assert.ok(lost.some((event) => event.type === 'lost'));
    assert.equal(session.pinching, false);
});

test('two hands emit zoom without treating the pose as a click', () => {
    const session = createGestureSession();
    classifyHands([hand(0.35), hand(0.65)], session, 1000);
    const events = classifyHands([hand(0.3), hand(0.72)], session, 1100);
    assert.ok(events.some((event) => event.type === 'zoom'));
    assert.equal(events.some((event) => event.type === 'pinch-start'), false);
});

test('sensitive approval labels cannot be activated by gesture', () => {
    assert.equal(isSensitiveLabel('APPROVE'), true);
    assert.equal(isSensitiveLabel('START PRINT'), true);
    assert.equal(isSensitiveLabel('INSPECT TESTS'), false);
    const blocked = {
        closest(selector) {
            if (selector.includes('data-sensitive')) return this;
            return null;
        },
    };
    assert.equal(gestureMayActivate(blocked), false);
});
