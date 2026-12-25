export const LAYOUT_KEY = 'stark.workspace.layout';

export const DEFAULT_SIZES = {
    visualizer: { w: 550, h: 350 },
    chat: { w: 550, h: 220 },
    tools: { w: 500, h: 80 },
    cad: { w: 980, h: 680 },
    coding: { w: 980, h: 700 },
    browser: { w: 550, h: 380 },
    video: { w: 320, h: 180 },
    kasa: { w: 300, h: 380 },
    printer: { w: 380, h: 380 },
    memory: { w: 420, h: 460 },
    settings: { w: 420, h: 480 },
};

export function defaultPositions(width, height) {
    return {
        video: { x: 40, y: 80 },
        visualizer: { x: width / 2, y: height / 2 - 150 },
        chat: { x: width / 2, y: height / 2 + 100 },
        cad: { x: width / 2, y: height / 2 },
        coding: { x: width / 2, y: height / 2 },
        browser: { x: width / 2 - 300, y: height / 2 },
        kasa: { x: width / 2 + 350, y: height / 2 - 100 },
        printer: { x: width / 2 - 350, y: height / 2 - 100 },
        tools: { x: width / 2, y: height - 100 },
        memory: { x: 230, y: height / 2 },
        settings: { x: width - 200, y: height / 2 },
    };
}

export function clampPanel(pos, size, width, height) {
    const margin = 10;
    const top = 60;
    return {
        x: Math.max(size.w / 2 + margin, Math.min(width - size.w / 2 - margin, pos.x)),
        y: Math.max(size.h / 2 + margin + top, Math.min(height - size.h / 2 - margin, pos.y)),
    };
}

export function snapPanel(pos, size, width, height, threshold = 18) {
    const next = { ...pos };
    const left = pos.x - size.w / 2;
    const right = width - (pos.x + size.w / 2);
    const top = pos.y - size.h / 2;
    const bottom = height - (pos.y + size.h / 2);
    if (left < threshold) next.x = size.w / 2 + 8;
    if (right < threshold) next.x = width - size.w / 2 - 8;
    if (top < threshold + 48) next.y = size.h / 2 + 56;
    if (bottom < threshold) next.y = height - size.h / 2 - 8;
    return next;
}

export function recoverLayout(positions, sizes, width, height) {
    const recovered = {};
    Object.keys(positions || {}).forEach((id) => {
        const size = sizes[id] || { w: 240, h: 160 };
        recovered[id] = clampPanel(positions[id] || { x: width / 2, y: height / 2 }, size, width, height);
    });
    return recovered;
}

export function loadLayout() {
    try {
        const raw = localStorage.getItem(LAYOUT_KEY);
        return raw ? JSON.parse(raw) : null;
    } catch {
        return null;
    }
}

export function saveLayout(layout) {
    localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout));
}

export function clearLayout() {
    localStorage.removeItem(LAYOUT_KEY);
}
