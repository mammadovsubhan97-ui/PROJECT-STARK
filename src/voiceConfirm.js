// Keep this in step with backend/tool_policy.py is_voice_confirmation.
const PHRASES = new Set(['i confirm', 'jarvis i confirm']);

export function isVoiceConfirmation(text) {
    if (typeof text !== 'string') {
        return false;
    }
    const cleaned = text
        .toLowerCase()
        .replace(/[.!?,?]/g, ' ')
        .split(/\s+/)
        .filter(Boolean)
        .join(' ');
    return PHRASES.has(cleaned);
}
