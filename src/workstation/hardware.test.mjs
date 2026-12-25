import test from 'node:test';
import assert from 'node:assert/strict';
import { cadControlFromHardware, hardwareMayActivate } from './hardware.js';

test('simulated hardware can rotate, zoom, and inspect the lab model', () => {
    assert.equal(hardwareMayActivate('rotate_left'), true);
    assert.deepEqual(cadControlFromHardware('zoom_in'), { type: 'zoom', scale: 1.08 });
    assert.deepEqual(cadControlFromHardware('inspect'), { type: 'inspect' });
});

test('hardware controls cannot approve sensitive actions', () => {
    assert.equal(hardwareMayActivate('approve'), false);
    assert.equal(hardwareMayActivate('start_print'), false);
    assert.equal(hardwareMayActivate('login_done'), false);
    assert.equal(cadControlFromHardware('start_print'), null);
});
