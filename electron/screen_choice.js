/** Pick a display or window. This does not capture or store anything. */

function chooseSource(sources, hint, fallbackId) {
    const list = Array.isArray(sources) ? sources : [];
    const screens = list.filter((source) => source && source.kind === 'screen');
    const windows = list.filter((source) => source && source.kind === 'window');
    const text = String(hint || '').trim().toLowerCase();
    const wantsExternal = /\b(external|monitor|second display|other screen)\b/.test(text);
    const wantsBuiltIn = /\b(built-?in|macbook|internal|laptop display)\b/.test(text);

    if (wantsBuiltIn) {
        return screens.find((source) => source.internal) || null;
    }
    if (text) {
        const words = text.split(/\s+/).filter((word) => word.length > 2);
        const namedScreen = screens.find((source) => {
            const label = `${source.label || ''} ${source.name || ''}`.toLowerCase();
            return Boolean(label.trim()) && (label.includes(text) || words.some((word) => label.includes(word)));
        });
        if (namedScreen && !namedScreen.internal) {
            return namedScreen;
        }
    }
    if (wantsExternal) {
        return screens.find((source) => !source.internal) || null;
    }
    if (text) {
        const words = text.split(/\s+/).filter((word) => word.length > 2);
        const hit = windows.find((source) => {
            const name = String(source.name || '').toLowerCase();
            return name.includes(text) || words.some((word) => name.includes(word));
        });
        if (hit) {
            return hit;
        }
    }
    if (fallbackId === 'built-in' || fallbackId === 'internal') {
        return screens.find((source) => source.internal) || screens[0] || null;
    }
    if (fallbackId === 'external') {
        return screens.find((source) => !source.internal) || null;
    }
    if (fallbackId) {
        const exact = list.find((source) => source.id === fallbackId);
        if (exact) {
            return exact;
        }
    }
    return screens.find((source) => source.internal) || screens[0] || null;
}

function sourceForWindow(windows, number) {
    const id = String(number || '');
    if (!id || id === '0') {
        return null;
    }
    return windows.find((source) => {
        const value = String(source.id);
        return value === `window:${id}` || value.startsWith(`window:${id}:`);
    }) || null;
}

function boundsMatch(item, record) {
    return ['x', 'y', 'w', 'h'].every((key) => Math.abs(Number(item[key]) - Number(record[key])) <= 8);
}

function visibleOwned(item) {
    const alpha = item && item.alpha == null ? 1 : Number(item && item.alpha);
    return Boolean(item) && Number(item.layer) === 0 && alpha > 0;
}

function ownedMatch(item, record, appName) {
    const owner = String(appName || '').trim().toLowerCase();
    return visibleOwned(item)
        && String(item.owner || '').trim().toLowerCase() === owner
        && boundsMatch(item, record || {});
}

function sourceForOwnedWindow(windows, ownedItem, appName, record) {
    const byId = sourceForWindow(windows, ownedItem && ownedItem.id);
    if (byId) {
        return byId;
    }
    const owner = String(appName || '').trim().toLowerCase();
    const title = String((record && record.title) || '').trim().toLowerCase();
    const named = windows.filter((source) => {
        const name = String(source.name || '').trim().toLowerCase();
        if (!name) {
            return false;
        }
        return name === owner
            || (owner && name.includes(owner))
            || (title && (name === title || name.includes(title)));
    });
    return named.length === 1 ? named[0] : null;
}

function matchWindowSource(sources, record, appName, owned) {
    const windows = (Array.isArray(sources) ? sources : []).filter((source) => {
        return source && String(source.id || '').startsWith('window:');
    });
    const listed = Array.isArray(owned) ? owned : [];
    const windowId = String((record && record.window) || '');
    if (windowId && windowId !== '0') {
        const claimed = listed.find((item) => item && String(item.id) === windowId);
        if (listed.length === 0) {
            const byId = sourceForWindow(windows, windowId);
            if (byId) {
                return byId;
            }
        } else if (claimed && ownedMatch(claimed, record, appName)) {
            const found = sourceForOwnedWindow(windows, claimed, appName, record);
            if (found) {
                return found;
            }
        }
    }
    const matched = listed.filter((item) => ownedMatch(item, record, appName));
    if (matched.length !== 1) {
        return null;
    }
    return sourceForOwnedWindow(windows, matched[0], appName, record);
}

function settleFailure(last) {
    if (last && last.code === 'dialog') {
        return { code: 'dialog', detail: last.detail || '' };
    }
    if (last && last.code === 'not-front') {
        return { code: 'not-front', detail: last.detail || 'focus-unconfirmed' };
    }
    return { code: 'stale', detail: 'window-changed' };
}

function fitLongEdge(width, height, longEdge) {
    const long = Math.max(width || 0, height || 0);
    const limit = longEdge || 2048;
    if (!long || long <= limit) {
        return { width: width || 1, height: height || 1 };
    }
    const scale = limit / long;
    return {
        width: Math.max(1, Math.round(width * scale)),
        height: Math.max(1, Math.round(height * scale)),
    };
}

module.exports = { chooseSource, fitLongEdge, matchWindowSource, settleFailure };
