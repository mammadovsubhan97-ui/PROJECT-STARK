const test = require('node:test');
const assert = require('node:assert/strict');
const { chromeOpenArgs, findChrome, isSafariTarget } = require('./chrome_browser');

test('websites open in the existing Google Chrome app and never in Safari', () => {
    const apps = [
        { name: 'Safari', path: '/Applications/Safari.app' },
        { name: 'Google Chrome', path: '/Applications/Google Chrome.app' },
    ];
    const chrome = findChrome(apps);
    assert.equal(chrome.path, '/Applications/Google Chrome.app');
    const args = chromeOpenArgs(chrome.path, 'https://www.youtube.com/results?search_query=piano');
    assert.deepEqual(args, ['-a', '/Applications/Google Chrome.app', 'https://www.youtube.com/results?search_query=piano']);
    assert.equal(args.includes('--profile-directory'), false);
    assert.equal(args.includes('-n'), false);
    assert.equal(args.join(' ').includes('Safari'), false);
    assert.equal(findChrome([{ name: 'Safari', path: '/Applications/Safari.app' }]), null);
    assert.equal(chromeOpenArgs('/Applications/Safari.app', 'https://www.google.com/'), null);
    assert.equal(isSafariTarget('Safari', ''), true);
    assert.equal(isSafariTarget('Google Chrome', 'com.google.Chrome'), false);
});
