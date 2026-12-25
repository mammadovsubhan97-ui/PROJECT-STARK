'use strict';

function bundleIdFromInfo(text) {
    const match = String(text || '').match(/"CFBundleIdentifier"="([^"]+)"/);
    return match ? match[1] : '';
}

function sameBundle(front, target) {
    const left = String(front || '').trim().toLowerCase();
    const right = String(target || '').trim().toLowerCase();
    return Boolean(left) && left === right;
}

function focusConfirmed(code) {
    return code === 'listed' || code === 'geometry';
}

function needsReactivate(code) {
    return !code || code === 'not-front';
}

function launchFocusCode(alreadyOpen, frontConfirmed) {
    if (!frontConfirmed) {
        return 'unverified';
    }
    return alreadyOpen ? 'already-open' : 'opened';
}

function followupApplication(requested, current) {
    const named = String(requested || '').trim();
    if (named) {
        return named;
    }
    return String(current || '').trim();
}

module.exports = {
    bundleIdFromInfo,
    focusConfirmed,
    followupApplication,
    launchFocusCode,
    needsReactivate,
    sameBundle,
};
