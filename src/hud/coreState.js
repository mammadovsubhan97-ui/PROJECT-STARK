export const CORE_STATES = [
    'standby',
    'listening',
    'thinking',
    'speaking',
    'executing',
    'completed',
    'error',
];

export function deriveCoreState({
    standbyOn = false,
    conversationOn = false,
    muted = true,
    geminiSession = 'idle',
    executing = false,
    speakingLevel = 0,
    listeningLevel = 0,
    completedUntil = 0,
    socketConnected = false,
    now = Date.now(),
} = {}) {
    if (!socketConnected) return 'standby';
    if (geminiSession === 'failed') return 'error';
    if (executing) return 'executing';
    if (geminiSession === 'connecting' || geminiSession === 'reconnecting') return 'thinking';
    if (speakingLevel > 0.04) return 'speaking';
    if (completedUntil && now < completedUntil) return 'completed';
    if (conversationOn && !muted && listeningLevel > 0.03) return 'listening';
    if (conversationOn && !muted) return 'listening';
    if (standbyOn) return 'standby';
    return 'standby';
}
