const SENSITIVE_TEXT = [
    'APPROVE',
    'START PRINT',
    'LOGIN DONE',
    'CONFIRM',
    'AUTHORIZE',
    'ALLOW',
];

export function gestureMayActivate(element) {
    if (!element || typeof element.closest !== 'function') return false;
    if (element.closest('[data-sensitive="true"]')) return false;
    if (element.closest('[data-gesture-block="true"]')) return false;
    const clickable = element.closest('button, input, a, [role="button"], select, textarea');
    if (!clickable) return true;
    if (clickable.disabled) return false;
    const label = `${clickable.getAttribute('aria-label') || ''} ${clickable.textContent || ''}`.toUpperCase();
    if (SENSITIVE_TEXT.some((token) => label.includes(token))) return false;
    if (clickable.closest('[data-sensitive="true"]')) return false;
    return true;
}

export function isSensitiveLabel(label) {
    const text = String(label || '').toUpperCase();
    return SENSITIVE_TEXT.some((token) => text.includes(token));
}
