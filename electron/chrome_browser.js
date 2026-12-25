/** Open a page in the existing Google Chrome session. This does not change the default browser. */

function findChrome(apps) {
    const list = Array.isArray(apps) ? apps : [];
    return list.find((app) => (
        app
        && app.name === 'Google Chrome'
        && typeof app.path === 'string'
        && app.path.endsWith('/Google Chrome.app')
    )) || null;
}

function chromeOpenArgs(chromePath, url) {
    if (typeof chromePath !== 'string' || !chromePath.endsWith('/Google Chrome.app')) {
        return null;
    }
    if (typeof url !== 'string' || !/^https?:\/\//i.test(url)) {
        return null;
    }
    return ['-a', chromePath, url];
}

function isSafariTarget(name, bundle) {
    const plain = String(name || '').toLowerCase().replace(/'/g, '').split(/\s+/).filter(Boolean).join(' ');
    return plain === 'safari' || bundle === 'com.apple.Safari';
}

module.exports = {
    chromeOpenArgs,
    findChrome,
    isSafariTarget,
};
