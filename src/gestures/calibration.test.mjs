import test from 'node:test';
import assert from 'node:assert/strict';
import { calibrateFromSamples, DEFAULT_CALIBRATION } from './calibration.js';

test('calibration needs enough samples and keeps pinch hysteresis', () => {
    assert.equal(calibrateFromSamples([0.1, 0.11]), null);
    const calibrated = calibrateFromSamples([0.09, 0.1, 0.11, 0.1, 0.12, 0.11, 0.1, 0.105, 0.108]);
    assert.ok(calibrated.pinchOn < calibrated.pinchOff);
    assert.ok(calibrated.pinchOn >= 0.025);
    assert.ok(calibrated.pinchOff <= 0.13);
    assert.equal(DEFAULT_CALIBRATION.confidenceMin, 0.55);
});
