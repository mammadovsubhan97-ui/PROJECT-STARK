import test from 'node:test';
import assert from 'node:assert/strict';
import { deriveCoreState } from './coreState.js';

test('core state follows verified backend conditions', () => {
    assert.equal(deriveCoreState({ standbyOn: true, socketConnected: true }), 'standby');
    assert.equal(deriveCoreState({ conversationOn: true, muted: false, socketConnected: true }), 'listening');
    assert.equal(deriveCoreState({ conversationOn: true, muted: false, socketConnected: false }), 'standby');
    assert.equal(deriveCoreState({ geminiSession: 'connecting', socketConnected: true }), 'thinking');
    assert.equal(deriveCoreState({ speakingLevel: 0.2, socketConnected: true }), 'speaking');
    assert.equal(deriveCoreState({ executing: true, speakingLevel: 0.2, socketConnected: true }), 'executing');
    assert.equal(deriveCoreState({ geminiSession: 'failed', executing: true, socketConnected: true }), 'error');
    assert.equal(deriveCoreState({ completedUntil: 50, now: 10, socketConnected: true }), 'completed');
});
