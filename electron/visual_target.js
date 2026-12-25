const crypto = require('crypto');

function plain(text) {
    return String(text || '').toLowerCase().replace(/'/g, '').split(/\s+/).filter(Boolean).join(' ');
}

function boxOk(box) {
    if (!box) {
        return false;
    }
    const values = [box.x, box.y, box.w, box.h];
    if (values.some((value) => !Number.isInteger(value))) {
        return false;
    }
    if (box.w < 1 || box.h < 1 || box.x < 0 || box.y < 0) {
        return false;
    }
    return box.x + box.w <= 1000 && box.y + box.h <= 1000;
}

function mapTarget(box, bounds) {
    const across = (box.x + box.w / 2) / 1000;
    const down = (box.y + box.h / 2) / 1000;
    return {
        x: bounds.x + across * bounds.w,
        y: bounds.y + down * bounds.h,
    };
}

function aspectOk(image, bounds) {
    if (!image || !bounds || image.w < 1 || image.h < 1 || bounds.w < 1 || bounds.h < 1) {
        return false;
    }
    const imageRatio = image.w / image.h;
    const boundsRatio = bounds.w / bounds.h;
    return Math.abs(imageRatio - boundsRatio) / boundsRatio <= 0.04;
}

function stableTitle(title) {
    return plain(title).replace(/\s*@\s*\d+\s*:\s*\d+\s*$/, '').trim();
}

function sameWindow(before, after) {
    if (!before || !after) {
        return false;
    }
    return String(before.window || '') === String(after.window || '')
        && stableTitle(before.title) === stableTitle(after.title);
}

function boundsFresh(before, after) {
    if (!sameWindow(before, after)) {
        return false;
    }
    return ['x', 'y', 'w', 'h'].every((key) => Math.abs(Number(before[key]) - Number(after[key])) <= 8);
}

function pointInside(point, bounds) {
    return point.x >= bounds.x
        && point.y >= bounds.y
        && point.x <= bounds.x + bounds.w
        && point.y <= bounds.y + bounds.h;
}

function cueSet(cues) {
    return new Set(plain(Array.isArray(cues) ? cues.join(' ') : cues).split(' ').filter(Boolean));
}

function allowVisual(name, action, region, cues, box, label) {
    if (!boxOk(box)) {
        return false;
    }
    const where = plain(region);
    const marks = cueSet(cues);
    const asked = plain(label);
    if (!where || where === 'unknown' || where === 'shell' || marks.has('ambiguous')) {
        return false;
    }
    if (marks.has('prompt') || marks.has('shell') || marks.has('repl')) {
        return false;
    }
    if (marks.has('address') && !asked.includes('address')) {
        return false;
    }
    const thonny = plain(name).includes('thonny');
    const editorCue = marks.has('line_numbers') || marks.has('file_tab');
    const textCue = editorCue || marks.has('document') || marks.has('text_area') || marks.has('field') || marks.has('search');
    if (action === 'type' && thonny) {
        const center = (box.y + box.h / 2) / 1000;
        return where === 'editor' && editorCue && center < 0.55;
    }
    if (action === 'type') {
        return (where === 'editor' || where === 'field' || where === 'search') && textCue;
    }
    if (action === 'click') {
        return where === 'control' || where === 'editor' || where === 'field' || where === 'search';
    }
    return false;
}

function fileOpenPanel(title, role) {
    const named = plain(title);
    const kind = String(role || '');
    if (named !== 'open') {
        return false;
    }
    return kind === '' || kind === 'AXWindow' || kind === 'AXSheet' || kind === 'AXDialog' || kind === 'AXSystemDialog';
}

function openPanelClickAllowed(title) {
    const named = plain(title);
    return named === 'new document' || named === 'cancel';
}

function unexpectedDialog(title, role, label) {
    const kind = String(role || '');
    const named = plain(title);
    const dialog = kind === 'AXSheet' || kind === 'AXDialog' || kind === 'AXSystemDialog';
    const titled = ['open', 'save', 'print', 'export', 'alert', 'warning'].includes(named);
    if (!dialog && !titled) {
        return false;
    }
    return named !== plain(label);
}

function visualPayload(source) {
    const number = (value) => {
        const parsed = Number(value);
        return Number.isInteger(parsed) ? parsed : -1;
    };
    return {
        capture: typeof source.capture === 'string' ? source.capture : '',
        cues: typeof source.cues === 'string' ? source.cues : '',
        epoch: number(source.epoch),
        h: number(source.h),
        kind: source.kind === 'see' || source.kind === 'aim' ? source.kind : '',
        label: typeof source.label === 'string' ? source.label : '',
        name: typeof source.name === 'string' ? source.name : '',
        preview: source.preview === 'true' ? 'true' : 'false',
        region: typeof source.region === 'string' ? source.region : '',
        request: number(source.request),
        source: source.source === 'dictated' || source.source === 'generated' ? source.source : '',
        text: typeof source.text === 'string' ? source.text : '',
        w: number(source.w),
        x: number(source.x),
        y: number(source.y),
    };
}

function signVisual(payload, token) {
    return crypto.createHmac('sha256', token).update(JSON.stringify(payload)).digest('hex');
}

function verifyVisual(payload, signature, token) {
    if (!payload || typeof signature !== 'string' || !token) {
        return false;
    }
    const expected = signVisual(payload, token);
    const left = Buffer.from(expected);
    const right = Buffer.from(signature);
    return left.length === right.length && crypto.timingSafeEqual(left, right);
}

module.exports = {
    allowVisual,
    aspectOk,
    boundsFresh,
    boxOk,
    mapTarget,
    pointInside,
    sameWindow,
    stableTitle,
    signVisual,
    fileOpenPanel,
    openPanelClickAllowed,
    unexpectedDialog,
    verifyVisual,
    visualPayload,
};
