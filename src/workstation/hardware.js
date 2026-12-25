const ALLOWED = new Set([
    'rotate_left',
    'rotate_right',
    'zoom_in',
    'zoom_out',
    'inspect',
    'open_lab',
    'presentation_on',
    'presentation_off',
]);

const BLOCKED = new Set([
    'approve',
    'start_print',
    'login_done',
    'authorize',
    'confirm',
    'grant_print',
    'print_start',
]);

export function hardwareMayActivate(action) {
    const name = String(action || '').trim().toLowerCase();
    if (!name || BLOCKED.has(name)) return false;
    return ALLOWED.has(name);
}

export function cadControlFromHardware(action) {
    const name = String(action || '').trim().toLowerCase();
    if (name === 'rotate_left') return { type: 'rotate', radians: -0.18 };
    if (name === 'rotate_right') return { type: 'rotate', radians: 0.18 };
    if (name === 'zoom_in') return { type: 'zoom', scale: 1.08 };
    if (name === 'zoom_out') return { type: 'zoom', scale: 0.92 };
    if (name === 'inspect') return { type: 'inspect' };
    if (name === 'presentation_on') return { type: 'presentation', enabled: true };
    if (name === 'presentation_off') return { type: 'presentation', enabled: false };
    if (name === 'open_lab') return { type: 'open_lab' };
    return null;
}
