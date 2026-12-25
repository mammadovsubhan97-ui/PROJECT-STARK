export const CALIBRATION_KEY = 'stark.gesture.calibration';

export const DEFAULT_CALIBRATION = {
    pinchOn: 0.048,
    pinchOff: 0.07,
    confidenceMin: 0.55,
    sensitivity: 2,
};

export function loadCalibration() {
    try {
        const raw = localStorage.getItem(CALIBRATION_KEY);
        if (!raw) return { ...DEFAULT_CALIBRATION };
        const parsed = JSON.parse(raw);
        return {
            pinchOn: clamp(parsed.pinchOn, 0.02, 0.09, DEFAULT_CALIBRATION.pinchOn),
            pinchOff: clamp(parsed.pinchOff, 0.04, 0.14, DEFAULT_CALIBRATION.pinchOff),
            confidenceMin: clamp(parsed.confidenceMin, 0.35, 0.9, DEFAULT_CALIBRATION.confidenceMin),
            sensitivity: clamp(parsed.sensitivity, 1, 5, DEFAULT_CALIBRATION.sensitivity),
        };
    } catch {
        return { ...DEFAULT_CALIBRATION };
    }
}

export function saveCalibration(calibration) {
    localStorage.setItem(CALIBRATION_KEY, JSON.stringify(calibration));
}

export function calibrateFromSamples(samples) {
    const distances = (samples || []).map((item) => Number(item)).filter((item) => Number.isFinite(item) && item > 0);
    if (distances.length < 8) return null;
    const sorted = [...distances].sort((a, b) => a - b);
    const open = sorted[Math.floor(sorted.length * 0.8)];
    const pinchOn = Math.max(0.025, Math.min(0.08, open * 0.45));
    return {
        ...DEFAULT_CALIBRATION,
        pinchOn,
        pinchOff: Math.min(0.13, pinchOn + 0.022),
    };
}

function clamp(value, min, max, fallback) {
    const number = Number(value);
    if (!Number.isFinite(number)) return fallback;
    return Math.max(min, Math.min(max, number));
}
