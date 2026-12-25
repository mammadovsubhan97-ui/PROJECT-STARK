export function panelFrame({
    mode = 'normal',
    fullscreen = false,
    position,
    size,
    width,
    height,
}) {
    if (fullscreen || mode === 'expanded') {
        return {
            x: width / 2,
            y: height / 2,
            w: Math.max(320, width - 16),
            h: Math.max(240, height - 16),
        };
    }
    if (mode === 'minimized') {
        return {
            x: position.x,
            y: Math.max(72, position.y - size.h / 2 + 18),
            w: size.w,
            h: 36,
        };
    }
    return {
        x: position.x,
        y: position.y,
        w: size.w,
        h: size.h,
    };
}

export function nextPanelMode(current, action) {
    if (action === 'minimize') return current === 'minimized' ? 'normal' : 'minimized';
    if (action === 'expand') return current === 'expanded' ? 'normal' : 'expanded';
    return 'normal';
}
