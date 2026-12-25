const crypto = require('crypto');

const SHORTCUTS = new Set([
    'return', 'escape', 'tab', 'left', 'right', 'up', 'down', 'backspace',
    'cmd+a', 'cmd+c', 'cmd+z', 'cmd+s',
]);
const BLOCKED = ['terminal', 'iterm', 'script editor'];
const SENSITIVE = new Set(['run', 'delete', 'send', 'buy', 'purchase', 'submit', 'pay', 'close', 'quit', 'erase', 'format']);
const KINDS = new Set(['inspect', 'move', 'click', 'scroll', 'type', 'shortcut']);

function plain(text) {
    return String(text || '').toLowerCase().replace(/'/g, '').split(/\s+/).filter(Boolean).join(' ');
}

function blockedApplication(name) {
    const value = plain(name);
    return BLOCKED.some((word) => value.includes(word));
}

function sensitiveLabel(label) {
    const words = new Set(plain(label).split(' '));
    for (const word of SENSITIVE) {
        if (words.has(word)) {
            return true;
        }
    }
    return false;
}

function elementIdOk(value) {
    if (typeof value !== 'string' || !value || value.length > 80) {
        return false;
    }
    const parts = value.split('/');
    return parts.length <= 9 && parts.every((part) => /^\d{1,3}$/.test(part));
}

function textProvenance(source, text, preview) {
    if (source !== 'dictated' && source !== 'generated') {
        return 'provenance';
    }
    if (source === 'dictated' && (String(text).includes('\n') || String(text).includes('\r') || String(text).length > 120)) {
        return 'provenance';
    }
    if (source === 'generated' && preview !== 'true') {
        return 'provenance';
    }
    return '';
}

function shownText(text) {
    return typeof text === 'string' ? text : '';
}

function actionCurrent(state, generation) {
    return Boolean(state)
        && state.granted === true
        && state.cancelled === false
        && state.generation === generation;
}

function acceptableText(text) {
    if (typeof text !== 'string' || !text.trim() || text.length > 8000) {
        return false;
    }
    for (const char of text) {
        const code = char.codePointAt(0);
        if (code < 32 && char !== '\n' && char !== '\t') {
            return false;
        }
    }
    return true;
}

function canonicalInput(payload) {
    return JSON.stringify(payload);
}

function signInput(payload, token) {
    return crypto.createHmac('sha256', token).update(canonicalInput(payload)).digest('hex');
}

function verifyInput(payload, signature, token) {
    if (!payload || typeof signature !== 'string' || !token) {
        return false;
    }
    const expected = signInput(payload, token);
    const left = Buffer.from(expected);
    const right = Buffer.from(signature);
    return left.length === right.length && crypto.timingSafeEqual(left, right);
}

function inputPayload(source) {
    const amount = Number(source.amount);
    const epoch = Number(source.epoch);
    const request = Number(source.request);
    const kind = KINDS.has(source.kind) ? source.kind : '';
    return {
        amount: Number.isInteger(amount) ? amount : -1,
        direction: source.direction === 'up' || source.direction === 'down' ? source.direction : '',
        element: typeof source.element === 'string' ? source.element : '',
        epoch: Number.isInteger(epoch) ? epoch : -1,
        kind,
        label: typeof source.label === 'string' ? source.label : '',
        name: typeof source.name === 'string' ? source.name : '',
        preview: source.preview === 'true' ? 'true' : 'false',
        request: Number.isInteger(request) ? request : -1,
        shortcut: typeof source.shortcut === 'string' ? source.shortcut : '',
        source: source.source === 'dictated' || source.source === 'generated' ? source.source : '',
        text: typeof source.text === 'string' ? source.text : '',
    };
}

function actionError(payload) {
    if (!payload.kind || !payload.name || blockedApplication(payload.name)) {
        return 'blocked';
    }
    if (payload.kind === 'scroll' && payload.direction !== 'up' && payload.direction !== 'down') {
        return 'rejected';
    }
    if (payload.kind === 'shortcut' && !SHORTCUTS.has(payload.shortcut)) {
        return 'rejected';
    }
    if ((payload.kind === 'move' || payload.kind === 'click' || payload.kind === 'type') && !elementIdOk(payload.element)) {
        return 'rejected';
    }
    if (payload.kind === 'click' && (!payload.label || payload.label.length > 80)) {
        return 'rejected';
    }
    if (payload.kind === 'type' && (!acceptableText(payload.text) || textProvenance(payload.source, payload.text, payload.preview))) {
        return 'rejected';
    }
    return '';
}

function elementMatches(label, item) {
    if (!item) {
        return false;
    }
    const wanted = plain(label);
    const title = plain(item.title);
    const kind = plain(item.kind);
    if (!wanted) {
        return false;
    }
    if (title === wanted || (!title && (kind === wanted || wanted.includes(kind)))) {
        return true;
    }
    const words = wanted.split(' ').filter((word) => word.length > 3);
    const titleWords = new Set(title.split(' '));
    if (titleWords.has('address') && !words.includes('address')) {
        return false;
    }
    return words.length > 0 && words.some((word) => titleWords.has(word));
}

function helperLaunchArgs(appPath, files, prompt) {
    return [
        '-n', '-W', '-g',
        '-a', appPath,
        '--stdin', files.request,
        '--stdout', files.output,
        '--stderr', files.error,
        '--env', `JARVIS_AX_PROMPT=${prompt ? '1' : '0'}`,
    ];
}

function needsConfirm(payload) {
    if (payload.kind === 'shortcut' && payload.shortcut === 'cmd+s') {
        return true;
    }
    return payload.kind === 'click' && sensitiveLabel(payload.label);
}

module.exports = {
    SHORTCUTS,
    actionCurrent,
    actionError,
    blockedApplication,
    canonicalInput,
    elementIdOk,
    inputPayload,
    elementMatches,
    helperLaunchArgs,
    needsConfirm,
    sensitiveLabel,
    shownText,
    signInput,
    textProvenance,
    verifyInput,
};
