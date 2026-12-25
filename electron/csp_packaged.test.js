const test = require('node:test');
const assert = require('node:assert/strict');
const { buildContentSecurityPolicy } = require('../cspPolicy');

test('the packaged policy keeps loopback backend access and drops the Vite origin', () => {
    const policy = buildContentSecurityPolicy({ packaged: true, frameAncestors: true });
    assert.match(policy, /http:\/\/127\.0\.0\.1:8642/);
    assert.doesNotMatch(policy, /5173/);
    assert.match(policy, /frame-ancestors 'none'/);
});
