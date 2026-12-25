const PINCH_ON = 0.048;
const PINCH_OFF = 0.07;
const SWIPE_DX = 0.18;
const COOLDOWN_MS = 280;

export function createGestureSession() {
    return {
        pinching: false,
        dragging: false,
        lastSwipeAt: 0,
        lastClickAt: 0,
        lastPoint: null,
        lostFrames: 0,
        twoHandSpan: 0,
        twoHandAngle: 0,
    };
}

export function fingerDistance(a, b) {
    return Math.hypot((a?.x || 0) - (b?.x || 0), (a?.y || 0) - (b?.y || 0));
}

export function classifyHands(hands, session, now = Date.now(), sensitivity = 2, width = 1, height = 1, flipped = false, calibration = {}) {
    const pinchOn = Number(calibration.pinchOn) || PINCH_ON;
    const pinchOff = Number(calibration.pinchOff) || PINCH_OFF;
    const events = [];
    if (!hands || hands.length === 0) {
        session.lostFrames += 1;
        if (session.lostFrames > 8) {
            session.pinching = false;
            session.dragging = false;
            session.lastPoint = null;
            events.push({ type: 'lost' });
        }
        return events;
    }
    session.lostFrames = 0;
    const primary = hands[0];
    const index = primary[8];
    const thumb = primary[4];
    const pinchDistance = fingerDistance(index, thumb);
    const point = projectPoint(index, sensitivity, flipped, width, height);

    if (hands.length >= 2) {
        const other = hands[1][8];
        const span = fingerDistance(index, other);
        const angle = Math.atan2(other.y - index.y, other.x - index.x);
        if (session.twoHandSpan) {
            const scale = span / session.twoHandSpan;
            if (Math.abs(scale - 1) > 0.04) events.push({ type: 'zoom', scale });
            const rotate = angle - session.twoHandAngle;
            if (Math.abs(rotate) > 0.05) events.push({ type: 'rotate', radians: rotate });
        }
        session.twoHandSpan = span;
        session.twoHandAngle = angle;
        session.pinching = false;
        session.dragging = false;
        events.push({ type: 'pointer', ...point, pinch: false });
        return events;
    }
    session.twoHandSpan = 0;

    const pinchNow = session.pinching ? pinchDistance < pinchOff : pinchDistance < pinchOn;
    if (pinchNow && !session.pinching && now - session.lastClickAt > COOLDOWN_MS) {
        events.push({ type: 'pinch-start', ...point });
        session.lastClickAt = now;
        session.dragging = true;
    } else if (!pinchNow && session.pinching) {
        events.push({ type: 'pinch-end', ...point });
        session.dragging = false;
    } else if (pinchNow && session.dragging && session.lastPoint) {
        events.push({
            type: 'drag',
            dx: point.x - session.lastPoint.x,
            dy: point.y - session.lastPoint.y,
            ...point,
        });
    }
    session.pinching = pinchNow;

    if (!pinchNow && session.lastPoint && now - session.lastSwipeAt > 420) {
        const dx = (index.x || 0) - (session.lastPoint.nx || index.x);
        const dy = (index.y || 0) - (session.lastPoint.ny || index.y);
        if (Math.abs(dx) > SWIPE_DX && Math.abs(dx) > Math.abs(dy) * 1.4) {
            events.push({ type: 'swipe', direction: dx > 0 ? 'right' : 'left' });
            session.lastSwipeAt = now;
        } else if (Math.abs(dy) > SWIPE_DX && Math.abs(dy) > Math.abs(dx) * 1.4) {
            events.push({ type: 'scroll', direction: dy > 0 ? 'down' : 'up', amount: dy });
            session.lastSwipeAt = now;
        }
    }

    session.lastPoint = { ...point, nx: index.x, ny: index.y };
    events.push({ type: 'pointer', ...point, pinch: pinchNow });
    return events;
}

export function projectPoint(landmark, sensitivity = 2, flipped = false, width = 1, height = 1) {
    const rawX = flipped ? 1 - (landmark?.x || 0) : (landmark?.x || 0);
    const nx = clamp((rawX - 0.5) * sensitivity + 0.5);
    const ny = clamp(((landmark?.y || 0) - 0.5) * sensitivity + 0.5);
    return { x: nx * width, y: ny * height, nx, ny };
}

function clamp(value) {
    return Math.max(0, Math.min(1, value));
}
