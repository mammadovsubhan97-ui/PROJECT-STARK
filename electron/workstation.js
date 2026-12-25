const ALLOWED_HARDWARE_ACTIONS = new Set([
    'rotate_left',
    'rotate_right',
    'zoom_in',
    'zoom_out',
    'inspect',
    'open_lab',
    'presentation_on',
    'presentation_off',
]);

const BLOCKED_HARDWARE_ACTIONS = new Set([
    'approve',
    'start_print',
    'login_done',
    'authorize',
    'confirm',
    'grant_screen',
    'grant_control',
    'grant_input',
    'grant_blender',
    'grant_print',
    'grant_code',
    'grant_code_write',
    'grant_code_run',
    'printer_connect',
    'print_start',
]);

function displayId(display) {
    return display && display.id != null ? String(display.id) : '';
}

function listDisplays(displays) {
    return (displays || []).map((display) => ({
        id: displayId(display),
        label: display.label || (display.internal ? 'Built-in display' : 'External display'),
        internal: Boolean(display.internal),
        bounds: display.bounds || display.workArea || { x: 0, y: 0, width: 0, height: 0 },
        workArea: display.workArea || display.bounds || { x: 0, y: 0, width: 0, height: 0 },
    }));
}

function findDisplay(displays, wantedId) {
    const listed = listDisplays(displays);
    if (wantedId) {
        const match = listed.find((display) => display.id === String(wantedId));
        if (match) {
            return match;
        }
    }
    return listed.find((display) => !display.internal) || listed[0] || null;
}

function windowBoundsForDisplay(display, { fullscreen = false } = {}) {
    if (!display) {
        return null;
    }
    const area = fullscreen ? (display.bounds || display.workArea) : (display.workArea || display.bounds);
    if (!area) {
        return null;
    }
    return {
        x: area.x,
        y: area.y,
        width: Math.max(640, area.width),
        height: Math.max(480, area.height),
    };
}

function displayContainsPoint(display, point) {
    if (!display || !point) {
        return false;
    }
    const area = display.bounds || display.workArea;
    if (!area) {
        return false;
    }
    return point.x >= area.x
        && point.y >= area.y
        && point.x < area.x + area.width
        && point.y < area.y + area.height;
}

function recoverWindowPlacement({ displays, preferredDisplayId, windowBounds, fullscreen }) {
    const listed = listDisplays(displays);
    if (!listed.length) {
        return { ok: false, reason: 'no-display' };
    }
    const preferred = findDisplay(listed, preferredDisplayId);
    const current = listed.find((display) => displayContainsPoint(display, {
        x: (windowBounds && windowBounds.x) || 0,
        y: (windowBounds && windowBounds.y) || 0,
    }));
    const target = preferred || current || listed[0];
    const lostPreferred = Boolean(preferredDisplayId) && (!preferred || preferred.id !== String(preferredDisplayId));
    const offscreen = !current;
    return {
        ok: true,
        displayId: target.id,
        bounds: windowBoundsForDisplay(target, { fullscreen: Boolean(fullscreen) && !lostPreferred && !offscreen }),
        fullscreen: Boolean(fullscreen) && !lostPreferred && !offscreen,
        recovered: lostPreferred || offscreen,
        reason: lostPreferred ? 'display-disconnected' : offscreen ? 'window-offscreen' : 'stable',
    };
}

function normalizeWorkstationSettings(raw) {
    const source = raw && typeof raw === 'object' ? raw : {};
    return {
        enabled: Boolean(source.enabled),
        dashboardDisplayId: source.dashboardDisplayId ? String(source.dashboardDisplayId) : '',
        labDisplayId: source.labDisplayId ? String(source.labDisplayId) : '',
        presentation: Boolean(source.presentation),
        labFullscreen: Boolean(source.labFullscreen),
        hardwareMode: source.hardwareMode === 'simulated' ? 'simulated' : 'off',
    };
}

// Workstation mode is remembered between launches, but only an owner action opens the lab.
function mayOpenLab(state, request) {
    return Boolean(state && state.enabled && request && request.openLab === true);
}

function hardwareMayActivate(action) {
    const name = String(action || '').trim().toLowerCase();
    if (!name || BLOCKED_HARDWARE_ACTIONS.has(name)) {
        return false;
    }
    return ALLOWED_HARDWARE_ACTIONS.has(name);
}

function hardwareControlEvent(action, source) {
    const name = String(action || '').trim().toLowerCase();
    if (!hardwareMayActivate(name)) {
        return { ok: false, reason: 'blocked', action: name };
    }
    return {
        ok: true,
        action: name,
        source: source === 'usb' ? 'usb' : 'simulated',
    };
}

module.exports = {
    ALLOWED_HARDWARE_ACTIONS,
    BLOCKED_HARDWARE_ACTIONS,
    listDisplays,
    findDisplay,
    windowBoundsForDisplay,
    recoverWindowPlacement,
    normalizeWorkstationSettings,
    mayOpenLab,
    hardwareMayActivate,
    hardwareControlEvent,
};
