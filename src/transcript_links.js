const MARKDOWN_LINK = /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/gi;
const BARE_LINK = /https?:\/\/[^\s)>\]]+/gi;

export function publicHttpUrl(value) {
    if (typeof value !== 'string' || !value) {
        return '';
    }
    try {
        const parsed = new URL(value);
        if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
            return '';
        }
        if (parsed.username || parsed.password) {
            return '';
        }
        const host = parsed.hostname.toLowerCase();
        if (!host || host === 'localhost' || host.endsWith('.local') || host === '127.0.0.1') {
            return '';
        }
        return parsed.toString();
    } catch {
        return '';
    }
}

export function transcriptParts(text) {
    const source = String(text || '');
    const parts = [];
    let cursor = 0;
    const matches = [];
    for (const match of source.matchAll(MARKDOWN_LINK)) {
        matches.push({
            start: match.index,
            end: match.index + match[0].length,
            label: match[1],
            url: publicHttpUrl(match[2]),
        });
    }
    for (const match of source.matchAll(BARE_LINK)) {
        const start = match.index;
        const end = start + match[0].length;
        if (matches.some((item) => start >= item.start && start < item.end)) {
            continue;
        }
        matches.push({
            start,
            end,
            label: match[0].replace(/[.,;]+$/, ''),
            url: publicHttpUrl(match[0].replace(/[.,;]+$/, '')),
        });
    }
    matches.sort((left, right) => left.start - right.start);
    for (const match of matches) {
        if (match.start < cursor) {
            continue;
        }
        if (match.start > cursor) {
            parts.push({ type: 'text', text: source.slice(cursor, match.start) });
        }
        if (match.url) {
            parts.push({ type: 'link', text: match.label, url: match.url });
        } else {
            parts.push({ type: 'text', text: source.slice(match.start, match.end) });
        }
        cursor = match.end;
    }
    if (cursor < source.length) {
        parts.push({ type: 'text', text: source.slice(cursor) });
    }
    return parts.length ? parts : [{ type: 'text', text: source }];
}
