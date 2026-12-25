import test from 'node:test';
import assert from 'node:assert/strict';
import { publicHttpUrl, transcriptParts } from './transcript_links.js';

// Run with: node --test src/transcript_links.test.js

test('transcript citations become public links and ignore unsafe addresses', () => {
    const parts = transcriptParts('See [Python](https://www.python.org/doc/) and javascript:alert(1).');
    assert.deepEqual(
        parts.filter((item) => item.type === 'link'),
        [{ type: 'link', text: 'Python', url: 'https://www.python.org/doc/' }],
    );
    assert.equal(publicHttpUrl('https://docs.python.org/3/'), 'https://docs.python.org/3/');
    assert.equal(publicHttpUrl('javascript:alert(1)'), '');
    assert.equal(publicHttpUrl('http://127.0.0.1/secret'), '');
});
