// Reserved for a future on-device wake-word detector.
// The detector must not open the microphone. Call the registered listener,
// which starts conversation mode through the normal explicit path.

let wakeListener = null;

export function registerWakeWordListener(listener) {
    wakeListener = listener;
}

export function notifyWakeWord() {
    if (typeof wakeListener === 'function') {
        wakeListener();
    }
}
